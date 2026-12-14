"""Hierarchical Country -> State -> District -> Taluka -> Area/Village -> Pincode resolver."""

from __future__ import annotations

import json
from typing import Dict, List, Optional

from app.cache import cache_get, cache_set
from app.http_pool import get_http_client

# Built-in curated cascading tree for supported Indian regions + pincodes
INDIA_HIERARCHY: Dict[str, dict] = {
    "India": {
        "Maharashtra": {
            "Thane": {
                "Shahapur": [
                    {"area": "Vasind", "pincode": "421601", "lat": 19.4063, "lon": 73.2610},
                    {"area": "Asangaon", "pincode": "421601", "lat": 19.4408, "lon": 73.3090},
                    {"area": "Shahapur Town", "pincode": "421601", "lat": 19.4547, "lon": 73.3292},
                ],
                "Kalyan": [
                    {"area": "Khadakpada, Kalyan West", "pincode": "421301", "lat": 19.2529, "lon": 73.1420},
                    {"area": "Kalyan East", "pincode": "421306", "lat": 19.2286, "lon": 73.1394},
                    {"area": "Dombivli East (Pimpleshwar Mandir)", "pincode": "421201", "lat": 19.2124, "lon": 73.0956},
                ],
                "Thane": [
                    {"area": "Upvan / Yeoor Hills, Thane West", "pincode": "400606", "lat": 19.2245, "lon": 72.9585},
                    {"area": "Kasarvadavali / Ghodbunder Road", "pincode": "400615", "lat": 19.2665, "lon": 72.9660},
                    {"area": "Naupada / Thane Station", "pincode": "400602", "lat": 19.1904, "lon": 72.9718},
                ],
                "Bhiwandi": [
                    {"area": "Gokul Nagar, Bhiwandi", "pincode": "421302", "lat": 19.2980, "lon": 73.0630},
                ],
                "Ulhasnagar": [
                    {"area": "Sidhi Vinayak Nagar, Ulhasnagar", "pincode": "421001", "lat": 19.2356, "lon": 73.1591},
                    {"area": "Vithalwadi, Ulhasnagar", "pincode": "421004", "lat": 19.2165, "lon": 73.1642},
                ],
                "Navi Mumbai": [
                    {"area": "Vashi (Kopripada)", "pincode": "400703", "lat": 19.0771, "lon": 72.9986},
                    {"area": "Mahape", "pincode": "400710", "lat": 19.1135, "lon": 73.0169},
                    {"area": "Nerul (Sector 19A)", "pincode": "400706", "lat": 19.0330, "lon": 73.0185},
                ],
            },
            "Mumbai": {
                "Kurla": [
                    {"area": "Kurla West", "pincode": "400070", "lat": 19.0728, "lon": 72.8826},
                    {"area": "Bandra Kurla Complex (BKC)", "pincode": "400051", "lat": 19.0653, "lon": 72.8680},
                ],
                "Andheri": [
                    {"area": "Chakala, Andheri East", "pincode": "400093", "lat": 19.1136, "lon": 72.8697},
                    {"area": "Andheri West", "pincode": "400058", "lat": 19.1197, "lon": 72.8464},
                ],
                "Powai / Bhandup": [
                    {"area": "Powai", "pincode": "400076", "lat": 19.1176, "lon": 72.9060},
                    {"area": "Mulund West", "pincode": "400080", "lat": 19.1726, "lon": 72.9565},
                ],
                "Borivali": [
                    {"area": "Borivali East", "pincode": "400066", "lat": 19.2288, "lon": 72.8541},
                ],
            },
            "Pune": {
                "Pune City": [
                    {"area": "Shivajinagar", "pincode": "411005", "lat": 18.5308, "lon": 73.8475},
                    {"area": "Kothrud", "pincode": "411038", "lat": 18.5074, "lon": 73.8077},
                ],
                "Mulshi": [
                    {"area": "Hinjawadi Phase 1", "pincode": "411057", "lat": 18.5913, "lon": 73.7389},
                ],
            },
            "Nashik": {
                "Nashik": [
                    {"area": "Gangapur Road", "pincode": "422013", "lat": 20.0085, "lon": 73.7605},
                    {"area": "Panchavati / Hirawadi", "pincode": "422003", "lat": 20.0087, "lon": 73.8012},
                    {"area": "CIDCO / Ambad MIDC", "pincode": "422009", "lat": 19.9612, "lon": 73.7493},
                    {"area": "Makhamalabad", "pincode": "422003", "lat": 20.0320, "lon": 73.7880},
                ],
            },
        },
        "Delhi": {
            "New Delhi": {
                "Chanakyapuri": [
                    {"area": "Connaught Place", "pincode": "110001", "lat": 28.6315, "lon": 77.2167},
                ],
            },
            "East Delhi": {
                "Preet Vihar": [
                    {"area": "Anand Vihar", "pincode": "110092", "lat": 28.6469, "lon": 77.3164},
                ],
            },
            "South West Delhi": {
                "Dwarka": [
                    {"area": "Dwarka Sector 8", "pincode": "110077", "lat": 28.5670, "lon": 77.0680},
                ],
            },
        },
        "Karnataka": {
            "Bengaluru Urban": {
                "Bengaluru East": [
                    {"area": "Indiranagar", "pincode": "560038", "lat": 12.9784, "lon": 77.6408},
                    {"area": "Whitefield", "pincode": "560066", "lat": 12.9698, "lon": 77.7500},
                ],
                "Bengaluru South": [
                    {"area": "Koramangala", "pincode": "560034", "lat": 12.9352, "lon": 77.6245},
                ],
            },
        },
    }
}


def find_nearest_curated_area(lat: float, lon: float, max_km: float = 5.0) -> Optional[Dict[str, str]]:
    """Return nearest curated Indian hierarchy area within max_km for instant cloud-safe reverse geocode."""
    from app.data_providers.validator import haversine_km

    best_dist = max_km + 1e-6
    best_hit: Optional[Dict[str, str]] = None
    for state_name, districts in INDIA_HIERARCHY.get("India", {}).items():
        for dist_name, talukas in districts.items():
            for taluka_name, areas in talukas.items():
                for entry in areas:
                    d_km = haversine_km(lat, lon, float(entry["lat"]), float(entry["lon"]))
                    if d_km is not None and d_km < best_dist:
                        best_dist = d_km
                        best_hit = {
                            "country": "India",
                            "state": state_name,
                            "district": dist_name,
                            "taluka": taluka_name,
                            "area": entry["area"],
                            "pincode": entry["pincode"],
                            "label": f"{entry['area']}, {dist_name}",
                        }
    return best_hit


async def _open_meteo_geocode(query: str, count: int = 5, state_hint: str = "") -> List[Dict[str, object]]:
    """Query Open-Meteo's fast, cloud-friendly Geocoding API for Indian places."""
    q_clean = (query or "").strip()
    if len(q_clean) < 2 or q_clean.isdigit():
        return []
    client = get_http_client()
    try:
        resp = await client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": q_clean, "count": max(1, min(count, 10)), "language": "en", "format": "json", "countryCode": "IN"},
            timeout=4.0,
        )
        if resp.status_code != 200:
            return []
        raw_hits = resp.json().get("results") or []
    except Exception:
        return []

    if state_hint:
        sh = state_hint.strip().lower()
        hinted = [h for h in raw_hits if sh in str(h.get("admin1") or "").lower()]
        if hinted:
            raw_hits = hinted

    out: List[Dict[str, object]] = []
    for item in raw_hits[:count]:
        lat = item.get("latitude")
        lon = item.get("longitude")
        if lat is None or lon is None:
            continue
        name = str(item.get("name") or q_clean)
        parts = [name]
        for k in ("admin2", "admin1", "country"):
            v = item.get(k)
            if v and str(v) not in parts:
                parts.append(str(v))
        out.append({
            "display_name": ", ".join(parts),
            "name": name,
            "lat": float(lat),
            "lon": float(lon),
        })
    return out


async def search_india_locations(q: str, limit: int = 5) -> List[Dict[str, object]]:
    """Search Indian localities with cache, Open-Meteo Geocoding, curated presets, and Nominatim fallback."""
    q_norm = " ".join(q.strip().lower().split())
    cache_key = f"geo:search:v2:{q_norm}"
    cached = await cache_get(cache_key)
    if cached:
        try:
            parsed = json.loads(cached)
            if isinstance(parsed, list) and parsed:
                return parsed[:limit]
        except Exception:
            pass

    results: List[Dict[str, object]] = []
    seen_coords: set[tuple[float, float]] = set()

    def _add(item: Dict[str, object]) -> None:
        key = (round(float(item["lat"]), 3), round(float(item["lon"]), 3))
        if key not in seen_coords and len(results) < limit:
            seen_coords.add(key)
            results.append(item)

    # 1. Exact/substring hits from curated Indian hierarchy
    for state_name, districts in INDIA_HIERARCHY.get("India", {}).items():
        for dist_name, talukas in districts.items():
            for taluka_name, areas in talukas.items():
                for entry in areas:
                    haystack = f"{entry['area']} {taluka_name} {dist_name} {state_name} {entry['pincode']}".lower()
                    if q_norm in haystack:
                        _add({
                            "display_name": f"{entry['area']}, {taluka_name}, {dist_name}, {state_name}, India",
                            "name": entry["area"],
                            "lat": float(entry["lat"]),
                            "lon": float(entry["lon"]),
                        })

    # 2. Fast cloud-safe Open-Meteo Geocoding API
    for hit in await _open_meteo_geocode(q, count=limit):
        _add(hit)

    # 3. OSM Nominatim fallback for hyper-local street/suburb queries
    if not results:
        client = get_http_client()
        try:
            resp = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": f"{q}, India", "format": "jsonv2", "limit": limit, "addressdetails": 1},
                headers={"User-Agent": "UrbanAirQualityAssistant/1.2"},
                timeout=3.0,
            )
            if resp.status_code == 200:
                for item in resp.json():
                    _add({
                        "display_name": item.get("display_name", q),
                        "name": item.get("name") or q,
                        "lat": float(item["lat"]),
                        "lon": float(item["lon"]),
                    })
        except Exception:
            pass

    if results:
        await cache_set(cache_key, json.dumps(results), ttl_seconds=3600)
    return results


async def geocode_hierarchical_location(
    area: str,
    taluka: str = "",
    district: str = "",
    state: str = "",
    pincode: str = "",
    country: str = "India",
) -> Optional[tuple[float, float]]:
    """Geocode a Country->State->District->Taluka->Area->Pincode query via Nominatim + Open-Meteo fallback."""
    query_parts = [p for p in (area, taluka, district, state, pincode, country) if p and p != "NA"]
    q_str = ", ".join(query_parts)
    cache_key = f"geo:hier:{q_str.lower()}"
    cached = await cache_get(cache_key)
    if cached:
        data = json.loads(cached)
        return float(data["lat"]), float(data["lon"])

    client = get_http_client()
    # Try structured/specific Nominatim query first, then pincode+country fallback
    for attempt_q in (q_str, f"{pincode}, {district}, {state}, {country}" if pincode else q_str):
        try:
            resp = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": attempt_q, "format": "jsonv2", "limit": 1},
                headers={"User-Agent": "UrbanAirQualityAssistant/1.2"},
                timeout=3.0,
            )
            if resp.status_code == 200 and resp.json():
                hit = resp.json()[0]
                lat, lon = float(hit["lat"]), float(hit["lon"])
                await cache_set(cache_key, json.dumps({"lat": lat, "lon": lon}), ttl_seconds=86400)
                return lat, lon
        except Exception:
            continue

    # Cloud fallback: Open-Meteo Geocoding by area -> taluka -> district
    for candidate in (area, taluka, district):
        hits = await _open_meteo_geocode(candidate, count=2, state_hint=state)
        if hits:
            lat, lon = float(hits[0]["lat"]), float(hits[0]["lon"])
            await cache_set(cache_key, json.dumps({"lat": lat, "lon": lon}), ttl_seconds=86400)
            return lat, lon
    return None


async def lookup_india_pincode(pincode: str) -> Dict[str, object]:
    """Resolve any 6-digit Indian pincode into Country->State->District->Taluka->Areas + coords."""
    pin = pincode.strip()
    cache_key = f"geo:pin:{pin}"
    cached = await cache_get(cache_key)
    if cached:
        return json.loads(cached)

    client = get_http_client()
    resp = await client.get(f"https://api.postalpincode.in/pincode/{pin}", timeout=8.0)
    resp.raise_for_status()
    arr = resp.json()
    if not arr or arr[0].get("Status") != "Success" or not arr[0].get("PostOffice"):
        return {"found": False, "pincode": pin, "areas": []}

    pos = arr[0]["PostOffice"]
    first = pos[0]
    country = first.get("Country") or "India"
    state = first.get("State") or ""
    district = first.get("District") or ""
    taluka = first.get("Block") if first.get("Block") not in (None, "NA", "") else district

    # Build area/village list and geocode primary post-office area
    areas = []
    seen = set()
    for po in pos:
        name = po.get("Name")
        if not name or name in seen:
            continue
        seen.add(name)
        po_taluka = po.get("Block") if po.get("Block") not in (None, "NA", "") else taluka
        areas.append({
            "area": name,
            "taluka": po_taluka,
            "district": po.get("District") or district,
            "state": po.get("State") or state,
            "country": po.get("Country") or country,
            "pincode": pin,
        })

    coords = await geocode_hierarchical_location(
        area=areas[0]["area"] if areas else "",
        taluka=taluka,
        district=district,
        state=state,
        pincode=pin,
        country=country,
    )

    payload = {
        "found": True,
        "pincode": pin,
        "country": country,
        "state": state,
        "district": district,
        "taluka": taluka,
        "lat": coords[0] if coords else None,
        "lon": coords[1] if coords else None,
        "areas": areas,
    }
    await cache_set(cache_key, json.dumps(payload), ttl_seconds=86400 if coords else 300)
    return payload
