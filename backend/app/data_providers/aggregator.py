"""Three-level air quality aggregator with regional station map, WHO ratio, and observation logging."""

from __future__ import annotations

import asyncio
from typing import List, Optional

from app.cache import cache_get, cache_set
from app.circuit_breaker import CIRCUITS
from app.config import CITIES, get_settings
from app.data_providers.cpcb_ogd_client import fetch_cpcb_ogd_stations
from app.data_providers.open_meteo_client import fetch_open_meteo_context
from app.data_providers.openaq_client import fetch_openaq_nearby_stations
from app.data_providers.waqi_client import fetch_waqi_regional_bounds, fetch_waqi_station
from app.db.database import save_station_observations
from app.engines.naqi import compute_cpcb_naqi, compute_cpcb_naqi_detailed
from app.ml.predictor import predict_pm25_horizons
from app.schemas import (
    AirQualityOverview,
    DataSourceTier,
    FreshnessStatus,
    NearbyStationSummary,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)

MAX_GROUND_STATION_KM = 50.0
MAX_MAP_STATION_KM = 150.0


def _build_alerts(
    naqi: Optional[int],
    pm25: Optional[float],
    weather: WeatherSnapshot,
    source_tier: DataSourceTier,
) -> List[str]:
    alerts: List[str] = []
    if source_tier == DataSourceTier.CAMS_MODEL:
        alerts.append("No recent ground-station reading nearby; displaying Open-Meteo CAMS atmospheric model estimates.")
    elif source_tier == DataSourceTier.UNAVAILABLE:
        alerts.append("Air quality providers are currently unreachable. Follow general precautionary indoor air hygiene.")
        return alerts

    if (naqi is not None and naqi >= 301) or (pm25 is not None and pm25 >= 120):
        alerts.append("Very Poor / Severe particulate levels: avoid strenuous outdoor exercise and keep road-facing windows closed.")
    elif (naqi is not None and naqi >= 201) or (pm25 is not None and pm25 >= 90):
        alerts.append("Poor air quality: sensitive groups (children, seniors, asthma/COPD) should minimize prolonged outdoor exertion.")
    elif (naqi is not None and naqi >= 101) or (pm25 is not None and pm25 >= 60):
        alerts.append("Moderate air quality: schedule outdoor runs or errands during lower-traffic, higher-wind afternoon hours.")

    if weather.inversion_risk == "high":
        alerts.append(
            f"High winter inversion / stagnation risk (wind {weather.wind_speed_kmh or '--'} km/h): "
            "pollutants accumulate near ground level during night and early morning."
        )
    return alerts


async def _fetch_overview(
    location_id: str,
    city_name: str,
    state: str,
    latitude: float,
    longitude: float,
    cache_key: str,
    force_refresh: bool = False,
    country: str = "India",
    district: Optional[str] = None,
    taluka: Optional[str] = None,
    area: Optional[str] = None,
    pincode: Optional[str] = None,
) -> AirQualityOverview:
    if not force_refresh:
        cached = await cache_get(cache_key)
        if cached:
            return AirQualityOverview.model_validate_json(cached)

    settings = get_settings()
    flags: List[str] = []

    async def _guarded(name: str, coro):
        if not CIRCUITS.allow(name):
            return None
        try:
            res = await coro
            CIRCUITS.record_success(name)
            return res
        except Exception as exc:
            is_429 = "429" in str(exc)
            CIRCUITS.record_failure(name, immediate_trip=is_429)
            return exc

    om_res, cpcb_res, oaq_res, waqi_res, waqi_bounds_res = await asyncio.gather(
        _guarded("open_meteo", fetch_open_meteo_context(latitude, longitude)),
        _guarded("cpcb_ogd", fetch_cpcb_ogd_stations(city_name, latitude, longitude, settings.data_gov_in_api_key)),
        _guarded("openaq", fetch_openaq_nearby_stations(latitude, longitude, settings.openaq_api_key)),
        _guarded("waqi", fetch_waqi_station(latitude, longitude, settings.waqi_api_key)),
        _guarded("waqi", fetch_waqi_regional_bounds(latitude, longitude, settings.waqi_api_key)),
    )

    cams_pollutants: Optional[PollutantSet] = None
    weather = WeatherSnapshot()
    hourly_forecast = []
    if not isinstance(om_res, Exception) and om_res is not None:
        cams_pollutants, weather, hourly_forecast, om_flags = om_res
        flags.extend(om_flags)
    else:
        flags.append("Open-Meteo forecast/weather service unavailable.")

    # Pool ALL valid ground stations across CPCB, OpenAQ, and WAQI within local radius
    raw_candidates = []
    if isinstance(cpcb_res, list):
        raw_candidates.extend(cpcb_res)
    if isinstance(oaq_res, list):
        raw_candidates.extend(oaq_res)
    if not isinstance(waqi_res, Exception) and waqi_res is not None:
        raw_candidates.append(waqi_res)

    all_candidates = []
    rejected_far = []
    for item in raw_candidates:
        d_km = item[0].distance_km
        if d_km is not None and d_km <= MAX_GROUND_STATION_KM:
            all_candidates.append(item)
        else:
            rejected_far.append(item[0].station_name)
    if rejected_far and not all_candidates:
        flags.append(
            f"Excluded out-of-area station(s) > {int(MAX_GROUND_STATION_KM)} km away ({', '.join(rejected_far[:2])}); "
            "using local atmospheric model grid."
        )

    all_candidates.sort(
        key=lambda item: (
            0 if item[3] == FreshnessStatus.LIVE else 1,
            item[0].distance_km if item[0].distance_km is not None else 999.0,
        )
    )

    nearby_summaries: List[NearbyStationSummary] = []
    seen_names = set()
    for st, pol, _ts, fr, _age, _fl in all_candidates:
        norm_name = st.station_name.strip().lower()
        if norm_name in seen_names or st.latitude is None or st.longitude is None:
            continue
        if st.distance_km is not None and st.distance_km > MAX_MAP_STATION_KM:
            continue
        seen_names.add(norm_name)
        s_naqi, s_cat, _, _, _ = compute_cpcb_naqi(
            pol.model_dump(),
            enforce_min_pollutants=False,
            averaging_windows=pol.averaging_windows or None,
        )
        nearby_summaries.append(
            NearbyStationSummary(
                station_name=st.station_name,
                provider=st.provider,
                distance_km=st.distance_km,
                latitude=st.latitude,
                longitude=st.longitude,
                pm25=pol.pm25,
                naqi=s_naqi,
                naqi_category=s_cat,
                freshness=fr,
            )
        )

    # Merge wider regional WAQI map stations (up to 25 stations across corridor)
    if isinstance(waqi_bounds_res, list):
        for r_st in waqi_bounds_res:
            norm_name = r_st.station_name.strip().lower()
            if norm_name not in seen_names:
                seen_names.add(norm_name)
                nearby_summaries.append(r_st)
            if len(nearby_summaries) >= 25:
                break

    nearby_summaries.sort(key=lambda s: s.distance_km if s.distance_km is not None else 999.0)
    nearby_summaries = nearby_summaries[:25]

    ground_choice = all_candidates[0] if all_candidates else None
    indicative_naqi: Optional[int] = None
    indicative_cat: Optional[str] = None
    indicative_prom: Optional[str] = None

    if ground_choice is not None:
        station, pollutants, ts, freshness, age_min, st_flags = ground_choice
        flags.extend(st_flags)
        source_tier = DataSourceTier.GROUND_STATION
        is_ground = True
        last_measured_ist = ts.strftime("%Y-%m-%d %H:%M IST") if ts else None
        naqi_detail = compute_cpcb_naqi_detailed(
            pollutants.model_dump(),
            enforce_min_pollutants=True,
            averaging_windows=pollutants.averaging_windows or None,
        )
        naqi_val = naqi_detail["naqi"]
        naqi_cat = str(naqi_detail["category"])
        prominent = naqi_detail["prominent_pollutant"]
        validity_note = str(naqi_detail["note"])
        naqi_basis = str(naqi_detail["basis"])
        excluded_map = naqi_detail.get("excluded_pollutants") or {}
        if naqi_val is None:
            ind_detail = compute_cpcb_naqi_detailed(
                pollutants.model_dump(),
                enforce_min_pollutants=False,
            )
            if ind_detail["naqi"] is not None:
                indicative_naqi = ind_detail["naqi"]
                indicative_cat = str(ind_detail["category"])
                indicative_prom = ind_detail["prominent_pollutant"]
        if excluded_map:
            flags.append(
                "Excluded from official CPCB NAQI (non-compliant averaging window or unit): "
                + ", ".join(f"{k.upper()} ({r})" for k, r in excluded_map.items())
                + "."
            )
    elif cams_pollutants is not None:
        station = StationMetadata(
            station_id="cams_grid",
            station_name=f"{city_name} Atmospheric Grid (CAMS)",
            provider="Open-Meteo CAMS Model",
            distance_km=0.0,
            latitude=latitude,
            longitude=longitude,
        )
        pollutants = cams_pollutants
        source_tier = DataSourceTier.CAMS_MODEL
        freshness = FreshnessStatus.FORECAST
        is_ground = False
        age_min = None
        last_measured_ist = weather.timestamp_ist
        naqi_detail = compute_cpcb_naqi_detailed(
            pollutants.model_dump(),
            enforce_min_pollutants=True,
            averaging_windows=pollutants.averaging_windows or None,
        )
        naqi_val = naqi_detail["naqi"]
        naqi_cat = str(naqi_detail["category"])
        prominent = naqi_detail["prominent_pollutant"]
        naqi_basis = "cams_model_estimate" if naqi_val is not None else "unavailable"
        validity_note = f"Model-estimated AQI ({naqi_detail['note']})"
        flags.append("Fallback Level 2 active: no fresh ground station; using CAMS model estimates.")
    else:
        station = StationMetadata(
            station_name=f"{city_name} (No Active Station)",
            provider="Unavailable",
        )
        pollutants = PollutantSet()
        source_tier = DataSourceTier.UNAVAILABLE
        freshness = FreshnessStatus.UNAVAILABLE
        is_ground = False
        age_min = None
        last_measured_ist = None
        naqi_val, naqi_cat, prominent = None, "Unavailable", None
        naqi_basis = "unavailable"
        validity_note = "Insufficient verified data to compute CPCB NAQI."
        flags.append("Fallback Level 3 active: providers unreachable or stale.")

    # Compare against WHO 2021 24-hour PM2.5 guideline (15 ug/m3), not the 5 ug/m3 annual guideline
    who_ratio = round(pollutants.pm25 / 15.0, 1) if pollutants.pm25 is not None else None
    ml_summary = predict_pm25_horizons(
        location_id,
        pollutants.pm25,
        weather,
        hourly_forecast,
        current_source_tier=source_tier.value,
    )
    if ml_summary.model_name == "anchored_cams_meteorology_baseline":
        flags.append(
            "Outdoor forecast fallback active: serving CAMS + wind stagnation baseline instead of trained XGBoost model."
        )
        if source_tier == DataSourceTier.GROUND_STATION:
            flags.append(
                "Fallback kept ground-station PM2.5 separate from Open-Meteo CAMS forecast (no cross-regime blending)."
            )
        unavailable = (ml_summary.validation_summary or {}).get("unavailable_horizons") or []
        if unavailable:
            flags.append(
                "Outdoor fallback horizon(s) unavailable due to missing/invalid target timestamp: "
                + ", ".join(f"+{h}h" for h in unavailable)
                + "."
            )
    alerts = _build_alerts(naqi_val, pollutants.pm25, weather, source_tier)

    # Persist real-time station readings into SQLite for continuous ML dataset growth
    if nearby_summaries:
        obs_batch = [
            {
                "station_name": s.station_name,
                "city_name": city_name,
                "provider": s.provider,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "pm25": s.pm25,
                "naqi": s.naqi,
                "temperature_c": weather.temperature_c,
                "humidity_pct": weather.relative_humidity_pct,
                "wind_speed_kmh": weather.wind_speed_kmh,
            }
            for s in nearby_summaries
        ]
        try:
            await asyncio.to_thread(save_station_observations, obs_batch)
        except Exception:
            pass

    overview = AirQualityOverview(
        city_id=location_id,
        city_name=city_name,
        state=state,
        country=country,
        latitude=round(latitude, 5),
        longitude=round(longitude, 5),
        district=district,
        taluka=taluka,
        area=area,
        pincode=pincode,
        source_tier=source_tier,
        freshness=freshness,
        is_ground_measured=is_ground,
        last_measured_ist=last_measured_ist,
        age_minutes=age_min,
        station=station,
        nearby_stations=nearby_summaries,
        naqi=naqi_val,
        naqi_category=naqi_cat,
        naqi_basis=naqi_basis,
        prominent_pollutant=prominent,
        indicative_naqi=indicative_naqi,
        indicative_category=indicative_cat,
        indicative_prominent=indicative_prom,
        who_pm25_ratio=who_ratio,
        naqi_validity_note=validity_note,
        pollutants=pollutants,
        weather=weather,
        hourly_forecast=hourly_forecast,
        ml_forecast=ml_summary,
        validation_flags=flags,
        alerts=alerts,
    )
    await cache_set(cache_key, overview.model_dump_json(), ttl_seconds=600)
    return overview


async def get_city_air_quality(city_id: str, force_refresh: bool = False) -> AirQualityOverview:
    key = city_id.lower().strip()
    if key not in CITIES:
        key = "mumbai"
    city = CITIES[key]
    return await _fetch_overview(
        location_id=city.id,
        city_name=city.name,
        state=city.state,
        latitude=city.latitude,
        longitude=city.longitude,
        cache_key=f"aq:overview:v3:{key}",
        force_refresh=force_refresh,
    )


async def get_air_quality_by_coords(
    latitude: float,
    longitude: float,
    name: str = "Custom Location",
    state: str = "India",
    force_refresh: bool = False,
    country: str = "India",
    district: Optional[str] = None,
    taluka: Optional[str] = None,
    area: Optional[str] = None,
    pincode: Optional[str] = None,
) -> AirQualityOverview:
    coord_key = f"aq:coords:v4:{round(latitude, 3)}:{round(longitude, 3)}:{pincode or ''}"
    return await _fetch_overview(
        location_id=f"coords_{round(latitude, 3)}_{round(longitude, 3)}",
        city_name=name,
        state=state,
        latitude=latitude,
        longitude=longitude,
        cache_key=coord_key,
        force_refresh=force_refresh,
        country=country,
        district=district,
        taluka=taluka,
        area=area,
        pincode=pincode,
    )


async def warm_city_caches() -> None:
    """Pre-warm all configured cities concurrently in background."""
    await asyncio.gather(*(get_city_air_quality(cid) for cid in CITIES), return_exceptions=True)
