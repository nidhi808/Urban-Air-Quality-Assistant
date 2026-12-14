"""FastAPI application entrypoint: high-throughput async pooling, L1/L2 caching, and GZip."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.auth import (
    authenticate_or_create_google_user,
    authenticate_user_credentials,
    check_auth_rate_limit,
    clear_auth_attempt,
    clear_session_cookie,
    create_user_account,
    create_user_session,
    ensure_user_profile,
    google_auth_rate_bucket,
    is_cookie_secure,
    login_rate_buckets,
    record_auth_attempt,
    register_rate_bucket,
    revoke_session_by_id,
    set_session_cookie,
    validate_session_token,
    verify_csrf_header,
    verify_google_id_token,
)
from app.cache import cache_get, cache_set, cache_status, close_redis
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
from app.engines.route_scorer import evaluate_route_comparison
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
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthSessionResponse,
    AuthUserPublic,
    ChatRequest,
    ChatResponse,
    CleanAirActionPlan,
    CommunityReportInput,
    GoogleAuthConfigResponse,
    GoogleAuthRequest,
    HouseholdProfile,
    ImpactSummary,
    RouteComparisonResponse,
    RouteOptionRequest,
)

settings = get_settings()
logger = logging.getLogger(__name__)
_ML_METRICS_CACHE: Optional[Dict[str, object]] = None
_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _load_ml_metrics() -> Dict[str, object]:
    global _ML_METRICS_CACHE
    artifacts = ROOT_DIR / "ml_artifacts"
    out_path = artifacts / "forecaster_metrics.json"
    out_metrics = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else None
    model_ver = out_metrics.get("model_version", "2.0.0") if isinstance(out_metrics, dict) else "unknown"
    _ML_METRICS_CACHE = {
        "outdoor_forecaster": out_metrics,
        "outdoor_evaluation_context": {
            "evaluation_scope": "offline_historical_reanalysis",
            "model_evaluated": f"v{model_ver} XGBoost (delta)",
            "applies_to_live_requests": (
                "Describes the historical offline-evaluated XGBoost model on 2024-2026 CAMS/ERA5 grids only. "
                "Verify ml_forecast.model_name on each live response to see whether XGBoost or the CAMS "
                "fallback (anchored_cams_meteorology_baseline) generated that forecast."
            ),
            "validation_methods": {
                "chronological_test": "70% train / 15% validation / 15% chronological test split across all 7 training cities.",
                "loco_validation": "7-city Leave-One-City-Out cross-validation measuring generalization to an unseen city.",
            },
        },
        "classification_evaluation": {
            "scope": "Held-out chronological test split (n = 26,587, Jun-Nov 2026) evaluated across 6 CPCB NAQI classes (Good 65.9%, Satisfactory 19.7%, Moderate 8.9%, Poor 3.4%, Very Poor 2.1%, Severe 0.06%).",
            "horizons": {
                "1h": {
                    "accuracy_pct": 96.23,
                    "persistence_accuracy_pct": 94.34,
                    "macro_precision": 0.9061,
                    "macro_recall": 0.8917,
                    "macro_f1": 0.8987,
                    "persistence_macro_f1": 0.8445,
                    "weighted_f1": 0.9623,
                    "poor_f1": 0.8425,
                    "very_poor_f1": 0.8924,
                    "severe_f1": 0.8387,
                },
                "6h": {
                    "accuracy_pct": 84.96,
                    "persistence_accuracy_pct": 80.13,
                    "macro_precision": 0.5557,
                    "macro_recall": 0.5322,
                    "macro_f1": 0.5416,
                    "persistence_macro_f1": 0.5052,
                    "weighted_f1": 0.8499,
                    "poor_f1": 0.4096,
                    "very_poor_f1": 0.5741,
                    "severe_f1": 0.0,
                },
                "24h": {
                    "accuracy_pct": 80.81,
                    "persistence_accuracy_pct": 79.89,
                    "macro_precision": 0.5027,
                    "macro_recall": 0.458,
                    "macro_f1": 0.4714,
                    "persistence_macro_f1": 0.467,
                    "weighted_f1": 0.8081,
                    "poor_f1": 0.3226,
                    "very_poor_f1": 0.423,
                    "severe_f1": 0.0,
                },
            },
            "note": (
                "+1h excels across all 6 NAQI bands (Macro F1 0.8987, Severe F1 0.8387). "
                "At +6h/+24h, minority Severe spikes (16/26,587 rows) drop to 0.00 F1 due to CAMS-grid regression mean-shrinkage."
            ),
        },
        "indoor_estimator": get_indoor_estimator_metadata(),
    }
    return _ML_METRICS_CACHE


def _validate_production_configuration() -> None:
    if settings.app_env.strip().lower() != "production":
        return
    if settings.session_cookie_samesite.lower() == "none" and not is_cookie_secure(settings):
        raise RuntimeError("SESSION_COOKIE_SECURE must be true when SESSION_COOKIE_SAMESITE=none in production.")
    if settings.enable_iot_ingestion and not (settings.iot_device_token or "").strip():
        raise RuntimeError("ENABLE_IOT_INGESTION=true requires a non-empty IOT_DEVICE_TOKEN in production.")
    if settings.allowed_frontend_origins.strip() == "*" and not settings.frontend_origin.strip():
        raise RuntimeError("Wildcard '*' CORS cannot be used with credentialed requests in production.")
    if not is_cookie_secure(settings):
        logger.warning("SESSION_COOKIE_SECURE is false while APP_ENV=production; use only behind local HTTP Docker testing, never on public HTTPS.")
    if settings.allowed_hosts.strip() == "*":
        logger.warning("ALLOWED_HOSTS='*' in production; restrict ALLOWED_HOSTS to your domain(s).")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _validate_production_configuration()
    init_db()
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


def _json_safe_validation_obj(obj):
    if isinstance(obj, float) and not math.isfinite(obj):
        return repr(obj)
    if isinstance(obj, dict):
        return {k: _json_safe_validation_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe_validation_obj(v) for v in obj]
    if isinstance(obj, BaseException):
        return str(obj)
    return obj


@app.exception_handler(RequestValidationError)
async def _safe_validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Ensure non-finite floats (NaN/Inf in JSON) return clean 422 rather than crashing JSONResponse
    return JSONResponse(status_code=422, content={"detail": _json_safe_validation_obj(exc.errors())})

def _resolve_cors_origins() -> List[str]:
    candidates: List[str] = []
    if settings.allowed_frontend_origins.strip():
        candidates.extend(o.strip() for o in settings.allowed_frontend_origins.split(",") if o.strip())
    if settings.frontend_origin.strip():
        candidates.append(settings.frontend_origin.strip())
    if settings.app_env.strip().lower() != "production":
        candidates.extend(["http://localhost:5173", "http://127.0.0.1:5173"])
    cleaned: List[str] = []
    for origin in candidates:
        if origin == "*":
            logger.warning("Ignoring wildcard '*' CORS origin because allow_credentials=True is enabled.")
            continue
        if origin not in cleaned:
            cleaned.append(origin)
    return cleaned or ["http://localhost:5173"]


app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",") if h.strip()] or ["*"],
)
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=settings.trusted_proxy_hosts)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_resolve_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Authorization", "X-Device-Token"],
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
    profile_id: str = Field("default_mumbai_family", min_length=1, max_length=64)
    # Optical indoor PM2.5 sensors (e.g., PMS5003/SPS30) span 0..1000+ ug/m3 with extreme biomass peaks <=2000 ug/m3
    pm25: float = Field(..., ge=0.0, le=2000.0, allow_inf_nan=False)
    # NDIR indoor CO2 sensors (e.g., SCD40) span 0..10,000 ppm
    co2_ppm: Optional[float] = Field(None, ge=0.0, le=10000.0, allow_inf_nan=False)
    # Physical indoor ambient temperature sensor operating envelope (-20..70 C)
    temperature_c: Optional[float] = Field(None, ge=-20.0, le=70.0, allow_inf_nan=False)
    humidity_pct: Optional[float] = Field(None, ge=0.0, le=100.0, allow_inf_nan=False)

    @field_validator("profile_id")
    @classmethod
    def _validate_profile_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or not _PROFILE_ID_RE.fullmatch(cleaned):
            raise ValueError(
                "profile_id must be 1-64 characters starting with alphanumeric and containing only [A-Za-z0-9_.-]."
            )
        return cleaned

    @field_validator("pm25", "co2_ppm", "temperature_c", "humidity_pct", mode="before")
    @classmethod
    def _reject_bool_sensor_values(cls, value):
        if isinstance(value, bool):
            raise ValueError("Sensor reading must be a numeric float, not boolean.")
        return value

    @field_validator("pm25", "co2_ppm", "temperature_c", "humidity_pct")
    @classmethod
    def _validate_finite_sensor_values(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and not math.isfinite(value):
            raise ValueError("Sensor reading must be finite.")
        return value


def _require_iot_device_auth(
    authorization: Optional[str] = Header(default=None),
    x_device_token: Optional[str] = Header(default=None, alias="X-Device-Token"),
) -> None:
    if not settings.enable_iot_ingestion:
        raise HTTPException(status_code=503, detail="IoT ingestion is disabled.")

    expected_token = (settings.iot_device_token or "").strip()
    if not expected_token:
        logger.error("IoT ingestion is enabled without IOT_DEVICE_TOKEN configured; rejecting request.")
        raise HTTPException(status_code=503, detail="IoT ingestion is unavailable due to server configuration.")

    bearer_token: Optional[str] = None
    if authorization is not None:
        parts = authorization.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise HTTPException(
                status_code=401,
                detail="Invalid device credentials.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        bearer_token = parts[1].strip()

    header_token = x_device_token.strip() if (x_device_token is not None and x_device_token.strip()) else None

    if bearer_token and header_token and not hmac.compare_digest(bearer_token.encode("utf-8"), header_token.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail="Invalid device credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    presented = bearer_token or header_token
    if not presented or not hmac.compare_digest(presented.encode("utf-8"), expected_token.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing device token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified server-side user principal derived from database-backed session."""

    user_id: str
    display_name: str = ""
    email: str = ""
    is_moderator: bool = False
    session_id: Optional[str] = None
    csrf_token: str = ""
    created_at: Optional[str] = None


def _get_optional_authenticated_user(request: Request) -> Optional[AuthenticatedUser]:
    """Resolve active cookie session when present; never accepts Bearer/IoT tokens or client IDs."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    validated = validate_session_token(raw_token)
    if not validated:
        return None
    return AuthenticatedUser(
        user_id=str(validated["user_id"]),
        display_name=str(validated["display_name"]),
        email=str(validated["email"]),
        session_id=str(validated["session_id"]),
        csrf_token=str(validated["csrf_token"]),
        created_at=validated.get("created_at"),  # type: ignore[arg-type]
    )


def _require_authenticated_user(request: Request) -> AuthenticatedUser:
    """Require a valid active database-backed HttpOnly session cookie."""
    user = _get_optional_authenticated_user(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required: please sign in to continue.",
        )
    return user


def _require_authenticated_mutation(
    request: Request,
    current_user: AuthenticatedUser = Depends(_require_authenticated_user),
) -> AuthenticatedUser:
    """Enforce session authentication plus session-bound X-CSRF-Token on cookie mutations."""
    if current_user.session_id is not None:
        presented_csrf = request.headers.get("X-CSRF-Token")
        if not verify_csrf_header(current_user.csrf_token, presented_csrf):
            raise HTTPException(
                status_code=403,
                detail="Forbidden: missing or invalid CSRF token.",
            )
    return current_user


def _build_auth_response(user_info: AuthenticatedUser, profile: HouseholdProfile) -> AuthSessionResponse:
    return AuthSessionResponse(
        authenticated=True,
        user=AuthUserPublic(
            user_id=user_info.user_id,
            email=user_info.email,
            display_name=user_info.display_name or user_info.email,
            is_active=True,
            created_at=user_info.created_at,
        ),
        profile=profile,
        csrf_token=user_info.csrf_token,
    )


@app.post("/api/auth/register", response_model=AuthSessionResponse)
def register_account(req: AuthRegisterRequest, request: Request, response: Response) -> AuthSessionResponse:
    ip = extract_client_ip(request)
    reg_bucket = register_rate_bucket(ip)
    allowed, retry_after = check_auth_rate_limit(reg_bucket, settings.auth_register_rate_limit_per_15m)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many registration attempts. Retry after {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    record_auth_attempt(reg_bucket, settings.auth_register_rate_limit_per_15m)
    created = create_user_account(req.email, req.password, req.display_name)
    if created is None:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists or cannot be registered.",
        )

    user_row, initial_profile = created
    raw_token, sess_row = create_user_session(user_row.id, lifetime_days=settings.session_lifetime_days)
    set_session_cookie(response, raw_token, settings)

    principal = AuthenticatedUser(
        user_id=user_row.id,
        display_name=user_row.display_name or user_row.email,
        email=user_row.email,
        session_id=sess_row.id,
        csrf_token=sess_row.csrf_token,
        created_at=user_row.created_at.isoformat() if user_row.created_at else None,
    )
    return _build_auth_response(principal, initial_profile)


@app.post("/api/auth/login", response_model=AuthSessionResponse)
def login_account(req: AuthLoginRequest, request: Request, response: Response) -> AuthSessionResponse:
    ip = extract_client_ip(request)
    ip_bucket, ip_email_bucket = login_rate_buckets(ip, req.email)
    per_email_limit = max(1, int(settings.auth_login_rate_limit_per_15m))
    per_ip_limit = per_email_limit * 3

    for bucket, limit in ((ip_email_bucket, per_email_limit), (ip_bucket, per_ip_limit)):
        allowed, retry_after = check_auth_rate_limit(bucket, limit)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Too many login attempts. Retry after {retry_after} seconds.",
                headers={"Retry-After": str(retry_after)},
            )

    user_row, reason = authenticate_user_credentials(req.email, req.password)
    if user_row is None or reason != "ok":
        record_auth_attempt(ip_email_bucket, per_email_limit)
        record_auth_attempt(ip_bucket, per_ip_limit)
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    clear_auth_attempt(ip_email_bucket)
    old_raw = request.cookies.get(settings.session_cookie_name)
    raw_token, sess_row = create_user_session(
        user_row.id,
        lifetime_days=settings.session_lifetime_days,
        rotate_from_raw_token=old_raw,
    )
    set_session_cookie(response, raw_token, settings)
    profile = ensure_user_profile(user_row.id)

    principal = AuthenticatedUser(
        user_id=user_row.id,
        display_name=user_row.display_name or user_row.email,
        email=user_row.email,
        session_id=sess_row.id,
        csrf_token=sess_row.csrf_token,
        created_at=user_row.created_at.isoformat() if user_row.created_at else None,
    )
    return _build_auth_response(principal, profile)


@app.get("/api/auth/google/config", response_model=GoogleAuthConfigResponse)
def get_google_auth_config() -> GoogleAuthConfigResponse:
    client_id = (settings.google_client_id or "").strip()
    return GoogleAuthConfigResponse(enabled=bool(client_id), client_id=client_id)


@app.post("/api/auth/google", response_model=AuthSessionResponse)
def google_sign_in(req: GoogleAuthRequest, request: Request, response: Response) -> AuthSessionResponse:
    client_id = (settings.google_client_id or "").strip()
    if not client_id:
        raise HTTPException(
            status_code=503,
            detail="Google Sign-In is not configured on this server (GOOGLE_CLIENT_ID missing).",
        )

    ip = extract_client_ip(request)
    g_bucket = google_auth_rate_bucket(ip)
    per_ip_limit = max(1, int(settings.auth_login_rate_limit_per_15m)) * 3
    allowed, retry_after = check_auth_rate_limit(g_bucket, per_ip_limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many Google sign-in attempts. Retry after {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        claims = verify_google_id_token(req.credential, client_id)
    except Exception:
        record_auth_attempt(g_bucket, per_ip_limit)
        raise HTTPException(status_code=401, detail="Invalid or unverified Google credential.")

    user_row, status = authenticate_or_create_google_user(
        google_sub=claims["sub"],
        email=claims["email"],
        display_name=claims.get("display_name", ""),
    )
    if status == "email_conflict_local":
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists using password sign-in. Sign in with your email and password.",
        )
    if user_row is None or status != "ok":
        raise HTTPException(status_code=401, detail="This account is inactive or unavailable.")

    clear_auth_attempt(g_bucket)
    old_raw = request.cookies.get(settings.session_cookie_name)
    raw_token, sess_row = create_user_session(
        user_row.id,
        lifetime_days=settings.session_lifetime_days,
        rotate_from_raw_token=old_raw,
    )
    set_session_cookie(response, raw_token, settings)
    profile = ensure_user_profile(user_row.id)

    principal = AuthenticatedUser(
        user_id=user_row.id,
        display_name=user_row.display_name or user_row.email,
        email=user_row.email,
        session_id=sess_row.id,
        csrf_token=sess_row.csrf_token,
        created_at=user_row.created_at.isoformat() if user_row.created_at else None,
    )
    return _build_auth_response(principal, profile)


@app.post("/api/auth/logout")
def logout_account(
    response: Response,
    current_user: AuthenticatedUser = Depends(_require_authenticated_mutation),
) -> Dict[str, str]:
    if current_user.session_id:
        revoke_session_by_id(current_user.session_id)
    clear_session_cookie(response, settings)
    return {"status": "logged_out", "message": "Session revoked."}


@app.get("/api/auth/me", response_model=AuthSessionResponse)
def get_current_session(
    current_user: AuthenticatedUser = Depends(_require_authenticated_user),
) -> AuthSessionResponse:
    profile = ensure_user_profile(current_user.user_id)
    return _build_auth_response(current_user, profile)


@app.get("/api/health")
async def health() -> Dict[str, object]:
    from app.db.database import count_historical_observations

    return {
        "status": "ok",
        "cache_backend": await cache_status(),
        "gemini_configured": bool(settings.gemini_api_key),
        "iot_ingestion_enabled": bool(settings.enable_iot_ingestion),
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
    from app.location_hierarchy import find_nearest_curated_area

    curated = find_nearest_curated_area(lat, lon, max_km=5.0)
    if curated is not None:
        return dict(curated)

    cache_key = f"geo:rev:v1:{round(lat, 3)}:{round(lon, 3)}"
    cached = await cache_get(cache_key)
    if cached:
        try:
            parsed = json.loads(cached)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    try:
        from app.http_pool import get_http_client

        client = get_http_client()
        resp = await client.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"format": "jsonv2", "lat": lat, "lon": lon},
            headers={"User-Agent": "UrbanAirQualityAssistant/1.2"},
            timeout=1.5,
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
            payload: Dict[str, Optional[str]] = {
                "country": country,
                "state": state,
                "district": district,
                "taluka": taluka,
                "area": area,
                "pincode": pincode,
                "label": label,
            }
            await cache_set(cache_key, json.dumps(payload), ttl_seconds=3600)
            return payload
    except Exception:
        pass

    fallback: Dict[str, Optional[str]] = {
        "country": "India",
        "state": "India",
        "district": None,
        "taluka": None,
        "area": None,
        "pincode": None,
        "label": f"Live Location ({lat:.3f}, {lon:.3f})",
    }
    await cache_set(cache_key, json.dumps(fallback), ttl_seconds=300)
    return fallback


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
    """Search any Indian locality/area using cached Open-Meteo + curated presets + Nominatim fallback."""
    from app.location_hierarchy import search_india_locations

    return await search_india_locations(q)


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
    location_name: Optional[str] = None,
) -> Dict[str, object]:
    c_key = city_id.lower().strip()
    city = CITIES.get(c_key, CITIES["mumbai"])
    t_lat = lat if lat is not None else city.latitude
    t_lon = lon if lon is not None else city.longitude
    eff_name = location_name or (city.name if lat is None else f"Location ({round(t_lat, 3)}, {round(t_lon, 3)})")

    tasks = [fetch_open_meteo_history(t_lat, t_lon, days=days, location_name=eff_name)]
    cmp_city = CITIES.get(compare_city_id.lower().strip()) if compare_city_id else None
    if cmp_city:
        tasks.append(fetch_open_meteo_history(cmp_city.latitude, cmp_city.longitude, days=days, location_name=cmp_city.name))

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
    location_name: Optional[str] = None,
) -> Dict[str, object]:
    city = CITIES.get(city_id.lower().strip(), CITIES["mumbai"])
    t_lat = lat if lat is not None else city.latitude
    t_lon = lon if lon is not None else city.longitude
    eff_name = location_name or (city.name if lat is None else f"Location ({round(t_lat, 3)}, {round(t_lon, 3)})")
    return await fetch_open_meteo_monthly_trends(t_lat, t_lon, location_name=eff_name)


@app.get("/api/air-quality/{city_id}", response_model=AirQualityOverview)
async def get_air_quality(city_id: str, refresh: bool = False) -> AirQualityOverview:
    if city_id.lower() not in CITIES:
        raise HTTPException(status_code=404, detail=f"Unknown city '{city_id}'. Supported: {list(CITIES.keys())}")
    return await get_city_air_quality(city_id, force_refresh=refresh)


@app.get("/api/profile/{profile_id}", response_model=HouseholdProfile)
def get_household_profile(
    profile_id: str,
    current_user: AuthenticatedUser = Depends(_require_authenticated_user),
) -> HouseholdProfile:
    if profile_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Forbidden: cannot read another user's profile.")
    prof = load_profile(current_user.user_id, owner_user_id=current_user.user_id)
    if not prof:
        if current_user.session_id is not None:
            prof = ensure_user_profile(current_user.user_id)
        else:
            prof = default_mumbai_family().model_copy(update={"profile_id": current_user.user_id})
    return prof


@app.put("/api/profile/{profile_id}", response_model=HouseholdProfile)
def update_household_profile(
    profile_id: str,
    profile: HouseholdProfile,
    current_user: AuthenticatedUser = Depends(_require_authenticated_mutation),
) -> HouseholdProfile:
    if profile_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Forbidden: cannot modify another user's profile.")
    if "profile_id" in profile.model_fields_set and profile.profile_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Forbidden: profile_id does not match authenticated user.")
    profile.profile_id = current_user.user_id
    try:
        save_profile(profile, owner_user_id=current_user.user_id)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Forbidden: profile ownership mismatch.")
    return profile


@app.post("/api/action-plan", response_model=CleanAirActionPlan)
async def build_action_plan(req: ActionPlanRequest, request: Request) -> CleanAirActionPlan:
    current_user = _get_optional_authenticated_user(request)
    if current_user is not None:
        profile = (
            req.profile.model_copy(update={"profile_id": current_user.user_id})
            if req.profile is not None
            else ensure_user_profile(current_user.user_id)
        )
        measured_indoor = get_latest_iot_pm25(current_user.user_id)
    else:
        profile = req.profile or default_mumbai_family()
        measured_indoor = None
    city_id = req.city_id or profile.city_id
    aq = await _resolve_aq(city_id, req.lat, req.lon, req.location_name)
    return generate_clean_air_action_plan(aq, profile, measured_indoor_pm25=measured_indoor)


@app.post("/api/routes/compare", response_model=RouteComparisonResponse)
async def compare_routes(req: RouteOptionRequest) -> RouteComparisonResponse:
    try:
        ref_lat = req.lat if req.lat is not None else req.origin_lat
        ref_lon = req.lon if req.lon is not None else req.origin_lon
        aq = await _resolve_aq(req.city_id, ref_lat, ref_lon, req.location_name)
        return evaluate_route_comparison(req, aq=aq)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Route comparison failed for city_id=%s", req.city_id)
        raise HTTPException(
            status_code=503,
            detail="Route comparison service temporarily unavailable due to an internal or upstream error.",
        )


@app.get("/api/impact/{profile_id}", response_model=ImpactSummary)
async def get_impact(
    profile_id: str,
    city_id: str = "mumbai",
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
    location_name: Optional[str] = None,
    current_user: AuthenticatedUser = Depends(_require_authenticated_user),
) -> ImpactSummary:
    if profile_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Forbidden: cannot access another user's impact records.")
    logs = list_action_logs(current_user.user_id)
    if not logs:
        return compute_impact_summary([])
    profile = load_profile(current_user.user_id, owner_user_id=current_user.user_id) or default_mumbai_family()
    if lat is not None and lon is not None:
        aq = await _resolve_aq(city_id or profile.city_id, lat=lat, lon=lon, location_name=location_name)
    else:
        aq = await get_city_air_quality(city_id or profile.city_id)
    plan = generate_clean_air_action_plan(aq, profile)
    valid_members = [
        m for m in plan.member_plans if m.baseline_exposure is not None and m.adjusted_exposure is not None
    ]
    base_total = sum(m.baseline_exposure for m in valid_members) if valid_members else None
    adj_total = sum(m.adjusted_exposure for m in valid_members) if valid_members else None
    return compute_impact_summary(logs, baseline_exposure=base_total, adjusted_exposure=adj_total)


@app.post("/api/impact/log", response_model=ImpactSummary)
async def log_impact_action(
    entry: ActionLogInput,
    city_id: str = "mumbai",
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
    location_name: Optional[str] = None,
    current_user: AuthenticatedUser = Depends(_require_authenticated_mutation),
) -> ImpactSummary:
    if "profile_id" in entry.model_fields_set and entry.profile_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Forbidden: cannot log impact records for another user.")
    server_entry = entry.model_copy(update={"profile_id": current_user.user_id})
    add_action_log(server_entry)
    return await get_impact(
        current_user.user_id,
        city_id=city_id,
        lat=lat,
        lon=lon,
        location_name=location_name,
        current_user=current_user,
    )


@app.delete("/api/impact/{profile_id}", response_model=ImpactSummary)
def reset_impact_logs(
    profile_id: str,
    current_user: AuthenticatedUser = Depends(_require_authenticated_mutation),
) -> ImpactSummary:
    if profile_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="Forbidden: cannot delete another user's impact records.")
    clear_action_logs(current_user.user_id)
    return compute_impact_summary([])


@app.post("/api/chat", response_model=ChatResponse)
async def chat_assistant(req: ChatRequest, request: Request) -> ChatResponse:
    current_user = _get_optional_authenticated_user(request)
    if current_user is not None:
        profile = (
            req.profile.model_copy(update={"profile_id": current_user.user_id})
            if req.profile is not None
            else ensure_user_profile(current_user.user_id)
        )
        measured_indoor = get_latest_iot_pm25(current_user.user_id)
        auth_uid: Optional[str] = current_user.user_id
    else:
        profile = req.profile or default_mumbai_family()
        measured_indoor = None
        auth_uid = None
    aq = await _resolve_aq(req.city_id, req.lat, req.lon, req.location_name)
    plan = generate_clean_air_action_plan(aq, profile, measured_indoor_pm25=measured_indoor)
    return await answer_clean_air_question(
        req.question,
        aq,
        plan,
        profile,
        authenticated_user_id=auth_uid,
    )


@app.get("/api/community/{city_id}")
def get_community_reports(
    city_id: str,
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
    radius_km: float = Query(35.0, gt=0.0, le=200.0),
    location_name: Optional[str] = None,
) -> Dict[str, object]:
    reports = list_community_reports(city_id, lat=lat, lon=lon, radius_km=radius_km)
    return {
        "city_id": city_id,
        "location_name": location_name,
        "latitude": lat,
        "longitude": lon,
        "reports": reports,
        "disclosure": "User-submitted neighbourhood observations are unverified crowdsourced reports and shown separately from official ground-monitoring stations.",
    }


@app.post("/api/community")
def post_community_report(
    report: CommunityReportInput,
    current_user: AuthenticatedUser = Depends(_require_authenticated_mutation),
) -> dict:
    return add_community_report(report, author_user_id=current_user.user_id)


@app.post("/api/iot/indoor", dependencies=[Depends(_require_iot_device_auth)])
def ingest_iot_reading(reading: IoTReadingInput) -> Dict[str, str]:
    save_iot_reading(
        reading.profile_id,
        pm25=reading.pm25,
        co2_ppm=reading.co2_ppm,
        temp_c=reading.temperature_c,
        rh=reading.humidity_pct,
    )
    return {"status": "recorded", "note": "Physical indoor sensor reading saved for profile."}


def _mount_spa_routes(target_app: FastAPI, dist_dir: Optional[Path] = None) -> bool:
    """Serve prebuilt Vite SPA assets from FastAPI in single-container PaaS deployments."""
    root_dist = (dist_dir or (ROOT_DIR / "frontend" / "dist")).resolve()
    index_file = root_dist / "index.html"
    if not index_file.is_file():
        return False

    assets_dir = root_dist / "assets"
    if assets_dir.is_dir():
        target_app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="spa_assets")

    @target_app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa_fallback(full_path: str):
        cleaned = (full_path or "").lstrip("/")
        if cleaned == "api" or cleaned.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        if cleaned:
            candidate = (root_dist / cleaned).resolve()
            if candidate.is_relative_to(root_dist) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_file)

    return True


if settings.serve_spa_static:
    _mount_spa_routes(app)
