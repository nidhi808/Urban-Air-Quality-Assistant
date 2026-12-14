"""CPCB / Open Government Data (OGD) India client."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

from app.data_providers.validator import (
    classify_freshness,
    haversine_km,
    parse_timestamp_ist,
    validate_pollutants,
)
from app.http_pool import get_http_client
from app.schemas import FreshnessStatus, PollutantSet, StationMetadata

OGD_CPCB_RESOURCE_ID = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"

CPCB_POLLUTANT_MAP = {
    "PM2.5": "pm25",
    "PM10": "pm10",
    "NO2": "no2",
    "SO2": "so2",
    "CO": "co",
    "OZONE": "o3",
    "O3": "o3",
    "NH3": "nh3",
}

StationCandidate = Tuple[StationMetadata, PollutantSet, Optional[datetime], FreshnessStatus, Optional[int], list[str]]


async def fetch_cpcb_ogd_stations(
    city_name: str,
    latitude: float,
    longitude: float,
    api_key: str,
    max_radius_km: float = 50.0,
) -> List[StationCandidate]:
    """Query OGD India CPCB real-time dataset and return all nearby fresh stations."""
    if not api_key:
        return []

    url = f"https://api.data.gov.in/resource/{OGD_CPCB_RESOURCE_ID}"
    city_token = city_name.split(",")[-1].strip()
    is_generic = not city_token or "location" in city_token.lower() or city_token.lower() == "india"

    params: Dict[str, object] = {
        "api-key": api_key,
        "format": "json",
        "limit": 400 if is_generic else 200,
    }
    if not is_generic:
        params["filters[city]"] = city_token

    client = get_http_client()
    resp = await client.get(url, params=params)
    if resp.status_code != 200:
        return []
    records = resp.json().get("records", [])
    if not records and not is_generic:
        # Retry unfiltered by city so suburban stations (e.g. Thane/Navi Mumbai/Noida) still match by GPS radius
        params.pop("filters[city]", None)
        params["limit"] = 400
        resp = await client.get(url, params=params)
        if resp.status_code != 200:
            return []
        records = resp.json().get("records", [])

    if not records:
        return []

    grouped: Dict[str, dict] = {}
    for rec in records:
        st_name = rec.get("station")
        if not st_name:
            continue
        bucket = grouped.setdefault(
            st_name,
            {
                "lat": rec.get("latitude"),
                "lon": rec.get("longitude"),
                "last_update": rec.get("last_update"),
                "pollutants": {},
            },
        )
        p_id = (rec.get("pollutant_id") or "").upper().strip()
        p_key = CPCB_POLLUTANT_MAP.get(p_id)
        avg_val = rec.get("pollutant_avg")
        if p_key and avg_val not in (None, "NA", ""):
            try:
                bucket["pollutants"][p_key] = float(avg_val)
            except ValueError:
                pass

    results: List[StationCandidate] = []
    for st_name, info in grouped.items():
        try:
            s_lat = float(info["lat"]) if info["lat"] else None
            s_lon = float(info["lon"]) if info["lon"] else None
        except (TypeError, ValueError):
            s_lat, s_lon = None, None
        dist = haversine_km(latitude, longitude, s_lat, s_lon) if (s_lat is not None and s_lon is not None) else 999.0
        if dist > max_radius_km:
            continue
        ts = parse_timestamp_ist(info["last_update"])
        freshness, age_min = classify_freshness(ts)
        if freshness != FreshnessStatus.UNAVAILABLE and info["pollutants"]:
            cleaned, flags = validate_pollutants(info["pollutants"])
            station = StationMetadata(
                station_id=st_name.lower().replace(" ", "_"),
                station_name=st_name,
                provider="CPCB / OGD India",
                distance_km=dist,
                latitude=s_lat,
                longitude=s_lon,
            )
            results.append((station, cleaned, ts, freshness, age_min, flags))

    results.sort(key=lambda item: item[0].distance_km or 999.0)
    return results


async def fetch_cpcb_ogd_station(
    city_name: str,
    latitude: float,
    longitude: float,
    api_key: str,
) -> Optional[StationCandidate]:
    stations = await fetch_cpcb_ogd_stations(city_name, latitude, longitude, api_key)
    return stations[0] if stations else None
