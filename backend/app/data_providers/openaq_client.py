"""OpenAQ v3 client with per-sensor freshness filtering, ppb->ug/m3 conversion, and 24h CPCB averaging."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from app.data_providers.validator import (
    IST,
    classify_freshness,
    haversine_km,
    parse_timestamp_ist,
    validate_pollutants,
)
from app.http_pool import get_http_client
from app.schemas import FreshnessStatus, PollutantSet, StationMetadata

PARAM_MAP = {
    "pm25": "pm25",
    "pm10": "pm10",
    "no2": "no2",
    "so2": "so2",
    "co": "co",
    "o3": "o3",
    "nh3": "nh3",
}

# Molecular weight conversion factors at 25C, 1 atm: ppb -> ug/m3 (CO -> mg/m3)
PPB_TO_UG_M3 = {
    "no2": 1.88,
    "so2": 2.62,
    "o3": 1.96,
    "nh3": 0.70,
}

StationCandidate = Tuple[
    StationMetadata,
    PollutantSet,
    Optional[datetime],
    FreshnessStatus,
    Optional[int],
    list[str],
]


def _convert_units(key: str, val: float, units: str) -> float:
    u = (units or "").lower().strip()
    if key == "co":
        if "ppb" in u:
            return val * 0.001145
        if "ppm" in u:
            return val * 1.145
        if "ug" in u or "µg" in u:
            return val / 1000.0
        return val
    if "ppb" in u and key in PPB_TO_UG_M3:
        return val * PPB_TO_UG_M3[key]
    return val


async def _fetch_sensor_24h_mean(sensor_id: int, units: str, key: str, headers: dict) -> Optional[float]:
    """Fetch last 24 hours of hourly values for a single sensor to compute CPCB-compliant rolling mean."""
    dt_from = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    client = get_http_client()
    try:
        resp = await client.get(
            f"https://api.openaq.org/v3/sensors/{sensor_id}/hours",
            headers=headers,
            params={"datetime_from": dt_from, "limit": 24},
            timeout=8.0,
        )
        if resp.status_code != 200:
            return None
        vals = []
        for row in resp.json().get("results", []):
            v = row.get("value")
            if v is None:
                continue
            conv = _convert_units(key, float(v), units)
            # Filter impossible sensor spikes (> 600 ug/m3 PM2.5, > 1000 PM10)
            if 0 <= conv <= (1000.0 if key == "pm10" else 600.0):
                vals.append(conv)
        if len(vals) >= 6:
            return round(sum(vals) / len(vals), 2)
    except Exception:
        pass
    return None


async def fetch_openaq_nearby_stations(
    latitude: float,
    longitude: float,
    api_key: str,
) -> List[StationCandidate]:
    """Discover nearby OpenAQ v3 locations within 25km, filtering stale sensors & converting units."""
    if not api_key:
        return []

    headers = {"X-API-Key": api_key}
    locations_url = "https://api.openaq.org/v3/locations"
    params = {
        "coordinates": f"{latitude},{longitude}",
        "radius": 25000,
        "limit": 60,
    }

    client = get_http_client()
    resp = await client.get(locations_url, headers=headers, params=params)
    if resp.status_code != 200:
        return []
    results = resp.json().get("results", [])
    if not results:
        return []

    candidates = []
    for loc in results:
        coords = loc.get("coordinates") or {}
        s_lat = coords.get("latitude")
        s_lon = coords.get("longitude")
        dist = haversine_km(latitude, longitude, s_lat, s_lon) if (s_lat and s_lon) else 999.0

        sensor_map: Dict[int, Tuple[str, str]] = {}
        for s in loc.get("sensors", []):
            param = s.get("parameter") or {}
            p_name = (param.get("name") or "").lower()
            p_units = (param.get("units") or "").lower()
            if p_name in PARAM_MAP:
                sensor_map[s["id"]] = (PARAM_MAP[p_name], p_units)

        if sensor_map:
            candidates.append((dist, loc, sensor_map))

    candidates.sort(key=lambda item: item[0])
    top_candidates = candidates[:8]
    latest_responses = await asyncio.gather(
        *(client.get(f"https://api.openaq.org/v3/locations/{loc['id']}/latest", headers=headers) for _, loc, _ in top_candidates),
        return_exceptions=True,
    )

    now_ist = datetime.now(IST)
    stations_out: List[StationCandidate] = []
    active_pm_sensors: List[Tuple[int, int, str, str]] = []  # (out_idx, sensor_id, key, units)

    for (dist, loc, sensor_map), latest_resp in zip(top_candidates, latest_responses):
        if isinstance(latest_resp, Exception) or latest_resp.status_code != 200:
            continue

        loc_id = loc["id"]
        best_per_key: Dict[str, Tuple[datetime, float, int, str]] = {}

        for m in latest_resp.json().get("results", []):
            sid = m.get("sensorsId")
            if sid not in sensor_map:
                continue
            key, units = sensor_map[sid]
            val = m.get("value")
            if val is None:
                continue

            dt_info = m.get("datetime") or {}
            ts = parse_timestamp_ist(dt_info.get("utc") or dt_info.get("local"))
            # CRITICAL: Reject each individual stale sensor (> 6h old) so 2022/old values never leak in!
            if ts is None or (now_ist - ts).total_seconds() > 6 * 3600:
                continue

            converted = _convert_units(key, float(val), units)
            if key not in best_per_key or ts > best_per_key[key][0]:
                best_per_key[key] = (ts, converted, sid, units)

        if not best_per_key:
            continue

        latest_ts = max(item[0] for item in best_per_key.values())
        freshness, age_min = classify_freshness(latest_ts, now_ist)
        if freshness == FreshnessStatus.UNAVAILABLE:
            continue

        raw_pollutants = {k: v[1] for k, v in best_per_key.items()}
        cleaned, flags = validate_pollutants(raw_pollutants)
        coords = loc.get("coordinates") or {}
        station = StationMetadata(
            station_id=str(loc_id),
            station_name=loc.get("name") or f"OpenAQ Station {loc_id}",
            provider=(loc.get("provider") or {}).get("name") or "OpenAQ v3",
            distance_km=dist,
            latitude=coords.get("latitude"),
            longitude=coords.get("longitude"),
        )
        out_idx = len(stations_out)
        stations_out.append((station, cleaned, latest_ts, freshness, age_min, flags))

        # Queue 24-hour rolling average fetch for the top 3 closest fresh stations
        if out_idx < 3:
            for pm_key in ("pm25", "pm10"):
                if pm_key in best_per_key:
                    _, _, sid, units = best_per_key[pm_key]
                    active_pm_sensors.append((out_idx, sid, pm_key, units))

    # Fetch true 24h rolling averages concurrently for top 3 stations so CPCB NAQI is accurate
    if active_pm_sensors:
        means = await asyncio.gather(
            *(_fetch_sensor_24h_mean(sid, units, pm_key, headers) for _, sid, pm_key, units in active_pm_sensors),
            return_exceptions=True,
        )
        updates: Dict[int, Dict[str, float]] = defaultdict(dict)
        for (out_idx, _, pm_key, _), mean_val in zip(active_pm_sensors, means):
            if isinstance(mean_val, float):
                updates[out_idx][pm_key] = mean_val

        for out_idx, avg_map in updates.items():
            st, cleaned, latest_ts, freshness, age_min, flags = stations_out[out_idx]
            spot_pm25 = cleaned.pm25
            spot_pm10 = cleaned.pm10
            new_data = cleaned.model_dump()
            if "pm25" in avg_map:
                new_data["pm25"] = avg_map["pm25"]
                new_data["spot_pm25"] = spot_pm25
            if "pm10" in avg_map:
                new_data["pm10"] = avg_map["pm10"]
                new_data["spot_pm10"] = spot_pm10
            flags.append("24h rolling mean computed from OpenAQ hourly history for CPCB NAQI compliance.")
            stations_out[out_idx] = (st, PollutantSet(**new_data), latest_ts, freshness, age_min, flags)

    return stations_out


async def fetch_openaq_nearest_station(
    latitude: float,
    longitude: float,
    api_key: str,
) -> Optional[StationCandidate]:
    stations = await fetch_openaq_nearby_stations(latitude, longitude, api_key)
    return stations[0] if stations else None
