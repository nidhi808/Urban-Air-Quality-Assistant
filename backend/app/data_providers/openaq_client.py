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
from app.engines.naqi import REQUIRED_CPCB_AVERAGING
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

# CPCB official averaging periods and minimum hourly coverage thresholds
# 24h metrics require >= 16 valid hours out of 24; 8h metrics (CO, O3) require >= 6 out of 8.
CPCB_WINDOW_HOURS: Dict[str, int] = {
    "pm25": 24,
    "pm10": 24,
    "no2": 24,
    "so2": 24,
    "nh3": 24,
    "co": 8,
    "o3": 8,
}
CPCB_MIN_HOURS: Dict[str, int] = {
    "pm25": 16,
    "pm10": 16,
    "no2": 16,
    "so2": 16,
    "nh3": 16,
    "co": 6,
    "o3": 6,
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


def _convert_units_with_meta(key: str, val: float, units: str) -> Tuple[Optional[float], str, Optional[str]]:
    """Convert raw OpenAQ value using explicit unit metadata without heuristic guesswork.

    Returns (converted_value, conversion_method, warning_or_error).
    If unit metadata is missing or unrecognized, returns (None, 'unverified_unit', warning).
    """
    u = (units or "").lower().strip()
    if key == "co":
        if "ppb" in u:
            warning = None
            if 0.0 < val < 10.0:
                warning = (
                    f"CO raw OpenAQ feed reports {val} ppb; converted faithfully using ppb->mg/m3 (* 0.001145) "
                    "without heuristic rescaling despite low ppb magnitude (verify upstream station unit metadata)."
                )
            return val * 0.001145, "ppb -> mg/m3 (* 0.001145)", warning
        if "ppm" in u:
            return val * 1.145, "ppm -> mg/m3 (* 1.145)", None
        if "ug" in u or "µg" in u or "ug/m" in u or "µg/m" in u:
            return val / 1000.0, "ug/m3 -> mg/m3 (/ 1000)", None
        if "mg" in u:
            return val, "native mg/m3", None
        return None, "unverified_unit", f"Unverified OpenAQ unit '{units or 'missing'}' for CO; value marked unavailable."

    if "ug" in u or "µg" in u:
        return val, "native ug/m3", None
    if "mg" in u:
        return val * 1000.0, "mg/m3 -> ug/m3 (* 1000)", None
    if "ppb" in u and key in PPB_TO_UG_M3:
        factor = PPB_TO_UG_M3[key]
        return val * factor, f"ppb -> ug/m3 (* {factor})", None
    if "ppm" in u and key in PPB_TO_UG_M3:
        factor = PPB_TO_UG_M3[key] * 1000.0
        return val * factor, f"ppm -> ug/m3 (* {factor})", None
    return None, "unverified_unit", f"Unverified OpenAQ unit '{units or 'missing'}' for {key.upper()}; value marked unavailable."


def _convert_units(key: str, val: float, units: str) -> Optional[float]:
    """Convert raw OpenAQ value to canonical CPCB unit (CO: mg/m3, others: ug/m3)."""
    converted, _, _ = _convert_units_with_meta(key, val, units)
    return converted


async def _fetch_sensor_rolling_mean(
    sensor_id: int,
    units: str,
    key: str,
    headers: dict,
    anchor_ts: Optional[datetime] = None,
) -> Dict[str, object]:
    """Fetch OpenAQ hourly series and compute CPCB-compliant rolling mean (24h or 8h)."""
    window_hours = CPCB_WINDOW_HOURS.get(key, 24)
    min_hours = CPCB_MIN_HOURS.get(key, 16)
    ref_utc = (anchor_ts.astimezone(timezone.utc) if anchor_ts else datetime.now(timezone.utc))
    cutoff_utc = ref_utc - timedelta(hours=window_hours)
    fetch_from_utc = cutoff_utc - timedelta(hours=2)
    dt_from = fetch_from_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    client = get_http_client()
    max_cap = 100.0 if key == "co" else (1000.0 if key == "pm10" else 2400.0 if key == "nh3" else 2000.0)
    try:
        resp = await client.get(
            f"https://api.openaq.org/v3/sensors/{sensor_id}/hours",
            headers=headers,
            params={"datetime_from": dt_from, "limit": max(24, window_hours + 6)},
            timeout=8.0,
        )
        if resp.status_code != 200:
            return {"status": "fetch_failed", "sample_hours": 0, "required_hours": min_hours, "window_hours": window_hours}

        raw_vals: List[float] = []
        conv_vals: List[float] = []
        for row in resp.json().get("results", []):
            v = row.get("value")
            if v is None:
                continue
            period = row.get("period") or {}
            dt_obj = row.get("datetime") or period.get("datetimeTo") or period.get("datetimeFrom") or {}
            if isinstance(dt_obj, dict):
                row_ts = parse_timestamp_ist(dt_obj.get("utc") or dt_obj.get("local"))
                if row_ts is not None:
                    row_utc = row_ts.astimezone(timezone.utc)
                    if row_utc < cutoff_utc or row_utc > ref_utc + timedelta(minutes=30):
                        continue
            f_val = float(v)
            conv, method, _ = _convert_units_with_meta(key, f_val, units)
            if conv is None:
                return {
                    "status": "unverified_unit",
                    "sample_hours": 0,
                    "required_hours": min_hours,
                    "window_hours": window_hours,
                    "conversion_method": method,
                }
            if 0.0 <= conv <= max_cap:
                raw_vals.append(f_val)
                conv_vals.append(conv)

        if len(conv_vals) >= min_hours:
            precision = 4 if key == "co" else 2
            return {
                "status": "valid",
                "mean": round(sum(conv_vals) / len(conv_vals), precision),
                "raw_mean": round(sum(raw_vals) / len(raw_vals), 4),
                "sample_hours": len(conv_vals),
                "required_hours": min_hours,
                "window_hours": window_hours,
                "window_tag": REQUIRED_CPCB_AVERAGING.get(key, "24h_avg"),
            }
        return {
            "status": "insufficient_window",
            "sample_hours": len(conv_vals),
            "required_hours": min_hours,
            "window_hours": window_hours,
        }
    except Exception:
        return {"status": "fetch_failed", "sample_hours": 0, "required_hours": min_hours, "window_hours": window_hours}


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
    top_candidates = candidates[:10]
    latest_responses = await asyncio.gather(
        *(client.get(f"https://api.openaq.org/v3/locations/{loc['id']}/latest", headers=headers) for _, loc, _ in top_candidates),
        return_exceptions=True,
    )

    now_ist = datetime.now(IST)
    stations_out: List[StationCandidate] = []
    active_rolling_sensors: List[Tuple[int, int, str, str, datetime]] = []  # (out_idx, sensor_id, key, units, ts)
    station_best_meta: Dict[int, Dict[str, Tuple[datetime, Optional[float], float, int, str, str]]] = {}

    for (dist, loc, sensor_map), latest_resp in zip(top_candidates, latest_responses):
        if isinstance(latest_resp, Exception) or latest_resp.status_code != 200:
            continue

        loc_id = loc["id"]
        best_per_key: Dict[str, Tuple[datetime, Optional[float], float, int, str, str]] = {}
        unit_warnings: List[str] = []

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

            raw_float = float(val)
            converted, method, warn_msg = _convert_units_with_meta(key, raw_float, units)
            if key not in best_per_key or ts > best_per_key[key][0]:
                best_per_key[key] = (ts, converted, raw_float, sid, units, method)
                if warn_msg:
                    unit_warnings.append(warn_msg)

        if not best_per_key:
            continue

        latest_ts = max(item[0] for item in best_per_key.values())
        freshness, age_min = classify_freshness(latest_ts, now_ist)
        if freshness == FreshnessStatus.UNAVAILABLE:
            continue

        raw_pollutants = {k: v[1] for k, v in best_per_key.items()}
        cleaned, flags = validate_pollutants(raw_pollutants)
        for uw in dict.fromkeys(unit_warnings):
            flags.append(uw)

        avg_win_map: Dict[str, str] = {}
        prov_map: Dict[str, Dict[str, object]] = {}
        for k, (k_ts, conv_v, raw_v, _sid, u_str, method_str) in best_per_key.items():
            clean_v = getattr(cleaned, k, None)
            win_status = "unverified_unit" if method_str == "unverified_unit" else "spot"
            avg_win_map[k] = win_status
            prov_map[k] = {
                "raw_value": raw_v,
                "raw_unit": u_str or "missing",
                "converted_value": clean_v,
                "target_unit": "mg/m3" if k == "co" else "ug/m3",
                "conversion_method": method_str,
                "averaging_window": win_status,
                "required_window": REQUIRED_CPCB_AVERAGING.get(k, "24h_avg"),
                "timestamp_ist": k_ts.strftime("%Y-%m-%d %H:%M IST"),
                "status": "unverified_unit" if method_str == "unverified_unit" else ("missing_or_invalid" if clean_v is None else "spot_only"),
            }
        cleaned = cleaned.model_copy(update={"averaging_windows": avg_win_map, "pollutant_provenance": prov_map})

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
        station_best_meta[out_idx] = best_per_key

    # Queue CPCB-compliant rolling averages ONLY for the winning local station (reduces OpenAQ burst calls ~4x)
    if stations_out:
        ranked_indices = sorted(
            range(len(stations_out)),
            key=lambda idx: (
                0 if stations_out[idx][3] == FreshnessStatus.LIVE else 1,
                stations_out[idx][0].distance_km if stations_out[idx][0].distance_km is not None else 999.0,
            ),
        )
        win_idx = ranked_indices[0]
        for p_key, (p_ts, _conv, _raw_v, sid, units, method_str) in station_best_meta[win_idx].items():
            if method_str != "unverified_unit":
                active_rolling_sensors.append((win_idx, sid, p_key, units, p_ts))

    # Fetch rolling averages concurrently so official CPCB NAQI uses true 24h & 8h windows
    if active_rolling_sensors:
        roll_results = await asyncio.gather(
            *(_fetch_sensor_rolling_mean(sid, units, p_key, headers, anchor_ts=p_ts) for _, sid, p_key, units, p_ts in active_rolling_sensors),
            return_exceptions=True,
        )
        by_station_roll: Dict[int, Dict[str, Dict[str, object]]] = defaultdict(dict)
        for (out_idx, _, p_key, _, _), roll_res in zip(active_rolling_sensors, roll_results):
            if isinstance(roll_res, dict):
                by_station_roll[out_idx][p_key] = roll_res

        for out_idx, roll_map in by_station_roll.items():
            st, cleaned, latest_ts, freshness, age_min, flags = stations_out[out_idx]
            new_data = cleaned.model_dump()
            avg_windows = dict(new_data.get("averaging_windows") or {})
            prov_map = dict(new_data.get("pollutant_provenance") or {})
            spot_pm25 = cleaned.pm25
            spot_pm10 = cleaned.pm10

            valid_rolling_keys: List[str] = []
            insufficient_keys: List[str] = []

            for p_key, rinfo in roll_map.items():
                status = rinfo.get("status")
                p_entry = dict(prov_map.get(p_key) or {})
                p_entry["sample_hours"] = rinfo.get("sample_hours", 0)
                p_entry["required_hours"] = rinfo.get("required_hours", CPCB_MIN_HOURS.get(p_key, 16))
                p_entry["window_hours"] = rinfo.get("window_hours", CPCB_WINDOW_HOURS.get(p_key, 24))

                if status == "valid":
                    mean_val = rinfo["mean"]
                    if p_key == "pm25":
                        new_data["spot_pm25"] = spot_pm25
                    elif p_key == "pm10":
                        new_data["spot_pm10"] = spot_pm10
                    new_data[p_key] = mean_val
                    win_tag = str(rinfo["window_tag"])
                    avg_windows[p_key] = win_tag
                    p_entry["spot_converted_value"] = p_entry.get("converted_value")
                    p_entry["raw_window_mean"] = rinfo.get("raw_mean")
                    p_entry["converted_value"] = mean_val
                    p_entry["averaging_window"] = win_tag
                    p_entry["status"] = "valid"
                    valid_rolling_keys.append(f"{p_key.upper()} ({win_tag}, {p_entry['sample_hours']}/{p_entry['window_hours']}h)")
                elif status == "unverified_unit":
                    new_data[p_key] = None
                    avg_windows[p_key] = "unverified_unit"
                    p_entry["converted_value"] = None
                    p_entry["averaging_window"] = "unverified_unit"
                    p_entry["status"] = "unverified_unit"
                else:
                    # Insufficient hourly coverage (or hourly endpoint unreachable): preserve spot telemetry in provenance,
                    # tag window so compute_cpcb_naqi NEVER mixes spot readings into official CPCB AQI.
                    win_status = "insufficient_window" if status == "insufficient_window" else "spot"
                    avg_windows[p_key] = win_status
                    p_entry["averaging_window"] = win_status
                    p_entry["status"] = win_status
                    if rinfo.get("sample_hours", 0) > 0:
                        insufficient_keys.append(
                            f"{p_key.upper()} ({rinfo['sample_hours']}/{p_entry['window_hours']}h < {p_entry['required_hours']}h)"
                        )

                prov_map[p_key] = p_entry

            new_data["averaging_windows"] = avg_windows
            new_data["pollutant_provenance"] = prov_map
            if valid_rolling_keys:
                flags.append(
                    "CPCB averaging windows computed from OpenAQ hourly history: "
                    + ", ".join(valid_rolling_keys)
                    + "."
                )
            if insufficient_keys:
                flags.append(
                    "Insufficient OpenAQ hourly coverage (excluded from official CPCB NAQI without spot substitution): "
                    + ", ".join(insufficient_keys)
                    + "."
                )
            stations_out[out_idx] = (st, PollutantSet(**new_data), latest_ts, freshness, age_min, flags)

    return stations_out


async def fetch_openaq_nearest_station(
    latitude: float,
    longitude: float,
    api_key: str,
) -> Optional[StationCandidate]:
    stations = await fetch_openaq_nearby_stations(latitude, longitude, api_key)
    return stations[0] if stations else None
