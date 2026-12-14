"""WAQI / AQICN supplementary ground-station & regional map-bounds client.

WAQI reports US-EPA AQI sub-indices; PM2.5 and PM10 are converted to physical ug/m3
concentrations using US-EPA piecewise linear inversion. Unverified gaseous IAQI
sub-indices (NO2, SO2, O3, CO) are explicitly excluded rather than treated as raw
physical concentrations.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from app.data_providers.validator import (
    classify_freshness,
    haversine_km,
    parse_timestamp_ist,
    validate_pollutants,
)
from app.http_pool import get_http_client
from app.schemas import FreshnessStatus, NearbyStationSummary, PollutantSet, StationMetadata
from app.engines.naqi import naqi_category, compute_sub_index

EPA_PM25_BREAKPOINTS = (
    (0, 50, 0.0, 12.0),
    (51, 100, 12.1, 35.4),
    (101, 150, 35.5, 55.4),
    (151, 200, 55.5, 150.4),
    (201, 300, 150.5, 250.4),
    (301, 400, 250.5, 350.4),
    (401, 500, 350.5, 500.4),
)

EPA_PM10_BREAKPOINTS = (
    (0, 50, 0.0, 54.0),
    (51, 100, 55.0, 154.0),
    (101, 150, 155.0, 254.0),
    (151, 200, 255.0, 354.0),
    (201, 300, 355.0, 424.0),
    (301, 400, 425.0, 504.0),
    (401, 500, 505.0, 604.0),
)


def _epa_aqi_to_conc(aqi_val: float, breakpoints: tuple) -> Optional[float]:
    try:
        num = float(aqi_val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < 0:
        return None
    for i_low, i_high, c_low, c_high in breakpoints:
        if num <= i_high:
            return round(((num - i_low) / max(1, i_high - i_low)) * (c_high - c_low) + c_low, 1)
    return breakpoints[-1][3]


async def fetch_waqi_station(
    latitude: float,
    longitude: float,
    api_key: str,
    max_radius_km: float = 50.0,
) -> Optional[Tuple[StationMetadata, PollutantSet, Optional[datetime], FreshnessStatus, Optional[int], list[str]]]:
    if not api_key:
        return None

    url = f"https://api.waqi.info/feed/geo:{latitude};{longitude}/"
    client = get_http_client()
    resp = await client.get(url, params={"token": api_key})
    if resp.status_code != 200:
        return None
    payload = resp.json()
    if payload.get("status") != "ok":
        return None

    data = payload.get("data") or {}
    iaqi = data.get("iaqi") or {}
    raw: Dict[str, Optional[float]] = {}
    excluded_gases: List[str] = []

    if "pm25" in iaqi and iaqi["pm25"].get("v") is not None:
        pm25_conc = _epa_aqi_to_conc(iaqi["pm25"]["v"], EPA_PM25_BREAKPOINTS)
        if pm25_conc is not None:
            raw["pm25"] = pm25_conc
    if "pm10" in iaqi and iaqi["pm10"].get("v") is not None:
        pm10_conc = _epa_aqi_to_conc(iaqi["pm10"]["v"], EPA_PM10_BREAKPOINTS)
        if pm10_conc is not None:
            raw["pm10"] = pm10_conc

    # WAQI iaqi gaseous entries are index values (scale/averaging period unverified for CPCB NAQI).
    # Exclude them instead of passing raw iaqi values or arbitrary multipliers downstream.
    for k in ("no2", "so2", "o3", "co"):
        if k in iaqi and isinstance(iaqi[k], dict) and iaqi[k].get("v") is not None:
            excluded_gases.append(k.upper())

    if not raw:
        return None

    time_info = data.get("time") or {}
    ts = parse_timestamp_ist(time_info.get("iso") or time_info.get("s"))
    freshness, age_min = classify_freshness(ts)
    if freshness == FreshnessStatus.UNAVAILABLE:
        return None

    city_info = data.get("city") or {}
    geo = city_info.get("geo") or []
    s_lat = float(geo[0]) if len(geo) >= 2 else None
    s_lon = float(geo[1]) if len(geo) >= 2 else None
    dist = haversine_km(latitude, longitude, s_lat, s_lon) if (s_lat is not None and s_lon is not None) else None
    if dist is None or dist > max_radius_km:
        return None

    cleaned, flags = validate_pollutants(raw)
    cleaned = cleaned.model_copy(
        update={
            "averaging_windows": {
                k: "epa_aqi_inversion"
                for k in ("pm25", "pm10")
                if getattr(cleaned, k, None) is not None
            }
        }
    )
    flags.append("WAQI PM2.5/PM10 concentrations converted from US-EPA AQI sub-indices.")
    if excluded_gases:
        flags.append(
            f"WAQI gaseous IAQI values excluded ({', '.join(excluded_gases)}): "
            "units/averaging periods unverified for physical ug/m3 or mg/m3 conversion."
        )
    else:
        flags.append("WAQI gaseous concentrations unavailable from verified physical measurements.")

    waqi_reported_aqi = data.get("aqi")
    if waqi_reported_aqi not in (None, "-", ""):
        try:
            waqi_aqi_num = float(waqi_reported_aqi)
            if math.isfinite(waqi_aqi_num) and waqi_aqi_num >= 0:
                flags.append(
                    f"WAQI feed reported US-EPA overall AQI={int(round(waqi_aqi_num))} "
                    "(distinct from CPCB NAQI, which requires >=3 verified physical pollutants)."
                )
        except (TypeError, ValueError):
            pass
    station = StationMetadata(
        station_id=str(data.get("idx") or "waqi"),
        station_name=city_info.get("name") or "WAQI Nearest Station",
        provider="WAQI / AQICN",
        distance_km=dist,
        latitude=s_lat,
        longitude=s_lon,
    )
    return station, cleaned, ts, freshness, age_min, flags


async def fetch_waqi_regional_bounds(
    latitude: float,
    longitude: float,
    api_key: str,
    span_deg: float = 0.80,
) -> List[NearbyStationSummary]:
    """Fetch all real-time stations across the ~160km regional corridor around (lat, lon)."""
    if not api_key:
        return []

    bounds = f"{latitude - span_deg},{longitude - span_deg},{latitude + span_deg},{longitude + span_deg}"
    client = get_http_client()
    resp = await client.get(
        "https://api.waqi.info/map/bounds/",
        params={"latlng": bounds, "token": api_key},
    )
    if resp.status_code != 200:
        return []
    payload = resp.json()
    if payload.get("status") != "ok":
        return []

    out: List[NearbyStationSummary] = []
    for item in payload.get("data", []):
        raw_aqi = item.get("aqi")
        if raw_aqi in (None, "-", ""):
            continue
        try:
            us_aqi = float(raw_aqi)
        except (TypeError, ValueError):
            continue

        s_lat = item.get("lat")
        s_lon = item.get("lon")
        if s_lat is None or s_lon is None:
            continue

        st_info = item.get("station") or {}
        st_name = st_info.get("name") or f"Station {item.get('uid')}"
        ts = parse_timestamp_ist(st_info.get("time"))
        freshness, _ = classify_freshness(ts)
        if freshness == FreshnessStatus.UNAVAILABLE:
            freshness = FreshnessStatus.DELAYED

        pm25_est = _epa_aqi_to_conc(us_aqi, EPA_PM25_BREAKPOINTS)
        if pm25_est is None:
            continue
        cpcb_sub = compute_sub_index("pm25", pm25_est)
        dist = haversine_km(latitude, longitude, float(s_lat), float(s_lon))

        out.append(
            NearbyStationSummary(
                station_name=st_name,
                provider="WAQI / AQICN",
                distance_km=dist,
                latitude=float(s_lat),
                longitude=float(s_lon),
                pm25=pm25_est,
                naqi=cpcb_sub,
                naqi_category=naqi_category(cpcb_sub),
                freshness=freshness,
            )
        )

    out.sort(key=lambda s: s.distance_km if s.distance_km is not None else 999.0)
    return out
