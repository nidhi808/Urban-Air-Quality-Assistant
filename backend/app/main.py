"""FastAPI application entrypoint: high-throughput async pooling, L1/L2 caching, and GZip."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.cache import cache_status, close_redis
from app.circuit_breaker import CIRCUITS
from app.config import CITIES, ROOT_DIR, get_settings
from app.rate_limit import check_rate_limit, extract_client_ip
from app.data_providers.aggregator import (
    get_air_quality_by_coords,
    get_city_air_quality,
    warm_city_caches,
)
from app.data_providers.open_meteo_client import (
    fetch_open_meteo_history,
    fetch_open_meteo_monthly_trends,
)
from app.db.database import (
    add_action_log,
    add_community_report,
    clear_action_logs,
    get_latest_iot_pm25,
    init_db,
    list_action_logs,
    list_community_reports,
    load_profile,
    save_iot_reading,
    save_profile,
)
from app.engines.impact import compute_impact_summary
from app.engines.route_scorer import evaluate_routes
from app.engines.routine_planner import default_mumbai_family, generate_clean_air_action_plan
from app.http_pool import close_http_client
from app.location_hierarchy import (
    INDIA_HIERARCHY,
    geocode_hierarchical_location,
    lookup_india_pincode,
)
from app.ml.indoor_model import get_indoor_estimator_metadata
from app.rag.assistant import answer_clean_air_question
from app.rag.retriever import get_retriever
from app.schemas import (
    ActionLogInput,
    AirQualityOverview,
    ChatRequest,
    ChatResponse,
    CleanAirActionPlan,
    CommunityReportInput,
    HouseholdProfile,
    ImpactSummary,
    RouteComparison,
    RouteOptionRequest,
)

settings = get_settings()
_ML_METRICS_CACHE: Optional[Dict[str, object]] = None


def _load_ml_metrics() -> Dict[str, object]:
    global _ML_METRICS_CACHE
    artifacts = ROOT_DIR / "ml_artifacts"
    out_path = artifacts / "forecaster_metrics.json"
    _ML_METRICS_CACHE = {
        "outdoor_forecaster": json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else None,
        "indoor_estimator": get_indoor_estimator_metadata(),
    }
    return _ML_METRICS_CACHE


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if load_profile("default_mumbai_family") is None:
        save_profile(default_mumbai_family())
    # Warm ML metrics + TF-IDF retriever synchronously; warm city AQI caches in background
    _load_ml_metrics()
    get_retriever()
    warm_task = asyncio.create_task(warm_city_caches())
    try:
        yield
    finally:
        warm_task.cancel()
        await asyncio.gather(close_http_client(), close_redis(), return_exceptions=True)


app = FastAPI(
    title="Urban Air Quality Assistant API",
    description="From AQI Awareness to Personal Air Quality Action Intelligence",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",") if h.strip()] or ["*"],
)
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=settings.trusted_proxy_hosts)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_ratelimit_and_timing_middleware(request: Request, call_next):
    start = time.perf_counter()
    path = request.url.path

    rl_limit = None
    rl_remaining = None
    if path.startswith("/api/") and path != "/api/health":
        ip = extract_client_ip(request)
        if path == "/api/chat":
            bucket, limit = "chat", settings.chat_rate_limit_per_min
        elif request.query_params.get("refresh") == "true":
            bucket, limit = "refresh", settings.refresh_rate_limit_per_min
        else:
            bucket, limit = "api", settings.rate_limit_per_min

        allowed, remaining, retry_after = await check_rate_limit(ip, bucket, limit, window_seconds=60)
        rl_limit, rl_remaining = limit, remaining
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded for '{bucket}'. Retry in {retry_after}s."},
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if rl_limit is not None:
        response.headers["X-RateLimit-Limit"] = str(rl_limit)
        response.headers["X-RateLimit-Remaining"] = str(rl_remaining)
    return response


class ActionPlanRequest(BaseModel):
    city_id: str = "mumbai"
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_name: Optional[str] = None
    profile: Optional[HouseholdProfile] = None


class IoTReadingInput(BaseModel):
    profile_id: str = "default_mumbai_family"
    pm25: float
    co2_ppm: Optional[float] = None
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None


@app.get("/api/health")
async def health() -> Dict[str, object]:
    from app.db.database import count_historical_observations

    return {
        "status": "ok",
        "cache_backend": await cache_status(),
        "gemini_configured": bool(settings.gemini_api_key),
        "openaq_configured": bool(settings.openaq_api_key),
        "cpcb_ogd_configured": bool(settings.data_gov_in_api_key),
        "waqi_configured": bool(settings.waqi_api_key),
        "provider_circuits": CIRCUITS.snapshot(),
        "live_observations_logged": count_historical_observations(),
        "cities": list(CITIES.keys()),
    }


@app.get("/api/ml/metrics")
def get_ml_metrics() -> Dict[str, object]:
    return _load_ml_metrics()


@app.get("/api/cities")
def list_cities() -> List[Dict[str, object]]:
    return [
        {
            "id": c.id,
            "name": c.name,
            "state": c.state,
            "latitude": c.latitude,
            "longitude": c.longitude,
            "winter_smog_profile": c.winter_smog_profile,
            "local_transit_options": list(c.local_transit_options),
        }
        for c in CITIES.values()
    ]


async def _reverse_geocode_details(lat: float, lon: float) -> Dict[str, Optional[str]]:
    try:
        from app.http_pool import get_http_client

        client = get_http_client()
        resp = await client.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"format": "jsonv2", "lat": lat, "lon": lon},
            headers={"User-Agent": "UrbanAirQualityAssistant/1.2"},
            timeout=2.5,
        )
        if resp.status_code == 200:
            addr = resp.json().get("address") or {}
            country = addr.get("country") or "India"
            state = addr.get("state") or "India"
            district = addr.get("state_district") or addr.get("county") or addr.get("city")
            taluka = addr.get("county") or addr.get("subdistrict") or addr.get("city_district") or district
            area = addr.get("suburb") or addr.get("neighbourhood") or addr.get("village") or addr.get("town") or addr.get("city")
            pincode = addr.get("postcode")
            label = f"{area}, {district or state}" if area else (district or state)
            return {
                "country": country,
                "state": state,
                "district": district,
                "taluka": taluka,
                "area": area,
                "pincode": pincode,
                "label": label,
            }
    except Exception:
        pass
    return {
        "country": "India",
        "state": "India",
        "district": None,
        "taluka": None,
        "area": None,
        "pincode": None,
        "label": f"Live Location ({lat:.3f}, {lon:.3f})",
    }


async def _resolve_aq(
    city_id: str,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    refresh: bool = False,
    country: Optional[str] = None,
    state: Optional[str] = None,
    district: Optional[str] = None,
    taluka: Optional[str] = None,
    area: Optional[str] = None,
    pincode: Optional[str] = None,
) -> AirQualityOverview:
    if lat is not None and lon is not None:
        details = await _reverse_geocode_details(lat, lon)
        eff_name = location_name if (location_name and location_name != "Custom Location") else (area or details["label"])
        return await get_air_quality_by_coords(
            lat,
            lon,
            name=eff_name,
            state=state or details["state"] or "India",
            force_refresh=refresh,
            country=country or details["country"] or "India",
            district=district or details["district"],
            taluka=taluka or details["taluka"],
            area=area or details["area"],
            pincode=pincode or details["pincode"],
        )
    return await get_city_air_quality(city_id, force_refresh=refresh)


@app.get("/api/locations/hierarchy")
def get_location_hierarchy() -> Dict[str, object]:
    """Return Country -> State -> District -> Taluka -> Area -> Pincode tree."""
    return INDIA_HIERARCHY


@app.get("/api/locations/pincode/{pincode}")
async def get_location_by_pincode(pincode: str) -> Dict[str, object]:
    if not pincode.isdigit() or len(pincode) != 6:
        raise HTTPException(status_code=400, detail="Please enter a valid 6-digit Indian pincode.")
    return await lookup_india_pincode(pincode)


@app.get("/api/locations/resolve")
async def resolve_hierarchical_location(
    country: str = "India",
    state: str = "",
    district: str = "",
    taluka: str = "",
    area: str = "",
    pincode: str = "",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> Dict[str, object]:
    if lat is None or lon is None:
        coords = await geocode_hierarchical_location(area, taluka, district, state, pincode, country)
        if not coords:
            raise HTTPException(status_code=404, detail="Could not geocode selected location.")
        lat, lon = coords
    return {
        "country": country,
        "state": state,
        "district": district,
        "taluka": taluka,
        "area": area or taluka or district,
        "pincode": pincode,
        "lat": lat,
        "lon": lon,
    }


@app.get("/api/geocode")
async def geocode_area(q: str = Query(..., min_length=2)) -> List[Dict[str, object]]:
    """Search any Indian locality/area using OpenStreetMap Nominatim."""
    try:
        from app.http_pool import get_http_client

        client = get_http_client()
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": f"{q}, India", "format": "jsonv2", "limit": 5, "addressdetails": 1},
            headers={"User-Agent": "UrbanAirQualityAssistant/1.1"},
            timeout=4.0,
        )
        if resp.status_code != 200:
            return []
        return [
            {
                "display_name": item.get("display_name", q),
                "name": item.get("name") or q,
                "lat": float(item["lat"]),
                "lon": float(item["lon"]),
            }
            for item in resp.json()
        ]
    except Exception:
        return []


@app.get("/api/air-quality/coords", response_model=AirQualityOverview)
async def get_air_quality_coords(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    name: str = "Custom Location",
    country: Optional[str] = None,
    state: Optional[str] = None,
    district: Optional[str] = None,
    taluka: Optional[str] = None,
    area: Optional[str] = None,
    pincode: Optional[str] = None,
    refresh: bool = False,
) -> AirQualityOverview:
    return await _resolve_aq(
        "mumbai",
        lat=lat,
        lon=lon,
        location_name=name,
        refresh=refresh,
        country=country,
        state=state,
        district=district,
        taluka=taluka,
        area=area,
        pincode=pincode,
    )


@app.get("/api/air-quality/history")
async def get_air_quality_history(
    city_id: str = "mumbai",
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
    days: int = Query(1, ge=1, le=30),
    compare_city_id: Optional[str] = None,
) -> Dict[str, object]:
    c_key = city_id.lower().strip()
    city = CITIES.get(c_key, CITIES["mumbai"])
    t_lat = lat if lat is not None else city.latitude
    t_lon = lon if lon is not None else city.longitude

    tasks = [fetch_open_meteo_history(t_lat, t_lon, days=days)]
    cmp_city = CITIES.get(compare_city_id.lower().strip()) if compare_city_id else None
    if cmp_city:
        tasks.append(fetch_open_meteo_history(cmp_city.latitude, cmp_city.longitude, days=days))

    results = await asyncio.gather(*tasks)
    primary = results[0]
    compare_data = results[1] if len(results) > 1 else None

    if compare_data and len(compare_data.get("points", [])) == len(primary.get("points", [])):
        for p1, p2 in zip(primary["points"], compare_data["points"]):
            p1["compare_naqi"] = p2["naqi"]
            p1["compare_pm25"] = p2["pm25"]

    primary["compare_city_name"] = cmp_city.name if cmp_city else None
    return primary


@app.get("/api/air-quality/monthly-trends")
async def get_air_quality_monthly_trends(
    city_id: str = "mumbai",
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
) -> Dict[str, object]:
    city = CITIES.get(city_id.lower().strip(), CITIES["mumbai"])
    t_lat = lat if lat is not None else city.latitude
    t_lon = lon if lon is not None else city.longitude
    return await fetch_open_meteo_monthly_trends(t_lat, t_lon)


@app.get("/api/air-quality/{city_id}", response_model=AirQualityOverview)
async def get_air_quality(city_id: str, refresh: bool = False) -> AirQualityOverview:
    if city_id.lower() not in CITIES:
        raise HTTPException(status_code=404, detail=f"Unknown city '{city_id}'. Supported: {list(CITIES.keys())}")
    return await get_city_air_quality(city_id, force_refresh=refresh)


@app.get("/api/profile/{profile_id}", response_model=HouseholdProfile)
def get_household_profile(profile_id: str) -> HouseholdProfile:
    prof = load_profile(profile_id)
    if not prof:
        prof = default_mumbai_family()
        prof.profile_id = profile_id
        save_profile(prof)
    return prof


@app.put("/api/profile/{profile_id}", response_model=HouseholdProfile)
def update_household_profile(profile_id: str, profile: HouseholdProfile) -> HouseholdProfile:
    profile.profile_id = profile_id
    save_profile(profile)
    return profile


@app.post("/api/action-plan", response_model=CleanAirActionPlan)
async def build_action_plan(req: ActionPlanRequest) -> CleanAirActionPlan:
    profile = req.profile or load_profile("default_mumbai_family") or default_mumbai_family()
    city_id = req.city_id or profile.city_id
    aq = await _resolve_aq(city_id, req.lat, req.lon, req.location_name)
    measured_indoor = get_latest_iot_pm25(profile.profile_id)
    return generate_clean_air_action_plan(aq, profile, measured_indoor_pm25=measured_indoor)


@app.post("/api/routes/compare", response_model=List[RouteComparison])
async def compare_routes(req: RouteOptionRequest) -> List[RouteComparison]:
    aq = await _resolve_aq(req.city_id, req.lat, req.lon, req.location_name)
    pm25 = aq.pollutants.pm25 or 75.0
    return evaluate_routes(req, pm25)


@app.get("/api/impact/{profile_id}", response_model=ImpactSummary)
async def get_impact(profile_id: str, city_id: str = "mumbai") -> ImpactSummary:
    logs = list_action_logs(profile_id)
    if not logs:
        return compute_impact_summary([])
    profile = load_profile(profile_id) or default_mumbai_family()
    aq = await get_city_air_quality(city_id or profile.city_id)
    plan = generate_clean_air_action_plan(aq, profile)
    base_total = sum(m.baseline_exposure for m in plan.member_plans)
    adj_total = sum(m.adjusted_exposure for m in plan.member_plans)
    return compute_impact_summary(logs, baseline_exposure=base_total, adjusted_exposure=adj_total)


@app.post("/api/impact/log", response_model=ImpactSummary)
async def log_impact_action(entry: ActionLogInput, city_id: str = "mumbai") -> ImpactSummary:
    add_action_log(entry)
    return await get_impact(entry.profile_id, city_id=city_id)


@app.delete("/api/impact/{profile_id}", response_model=ImpactSummary)
def reset_impact_logs(profile_id: str) -> ImpactSummary:
    clear_action_logs(profile_id)
    return compute_impact_summary([])


@app.post("/api/chat", response_model=ChatResponse)
async def chat_assistant(req: ChatRequest) -> ChatResponse:
    profile = req.profile or load_profile("default_mumbai_family") or default_mumbai_family()
    aq = await _resolve_aq(req.city_id, req.lat, req.lon, req.location_name)
    measured_indoor = get_latest_iot_pm25(profile.profile_id)
    plan = generate_clean_air_action_plan(aq, profile, measured_indoor_pm25=measured_indoor)
    return await answer_clean_air_question(req.question, aq, plan, profile)


@app.get("/api/community/{city_id}")
def get_community_reports(city_id: str) -> Dict[str, object]:
    reports = list_community_reports(city_id)
    return {
        "city_id": city_id,
        "reports": reports,
        "disclosure": "User-submitted neighbourhood observations are unverified crowdsourced reports and shown separately from official ground-monitoring stations.",
    }


@app.post("/api/community")
def post_community_report(report: CommunityReportInput) -> dict:
    return add_community_report(report)


@app.post("/api/iot/indoor")
def ingest_iot_reading(reading: IoTReadingInput) -> Dict[str, str]:
    save_iot_reading(
        reading.profile_id,
        pm25=reading.pm25,
        co2_ppm=reading.co2_ppm,
        temp_c=reading.temperature_c,
        rh=reading.humidity_pct,
    )
    return {"status": "recorded", "note": "Physical indoor sensor reading saved for profile."}
