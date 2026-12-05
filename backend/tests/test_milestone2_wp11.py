"""WP11 deployment, runtime smoke, real ML inference, SQLite restart persistence, and config tests."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app.db.database as db_mod
import app.main as main_mod
import app.ml.predictor as pred_mod
import app.rate_limit as rl_mod
from app.data_providers.validator import IST
from app.engines.routine_planner import default_mumbai_family, generate_clean_air_action_plan
from app.rag.assistant import answer_clean_air_question
from app.schemas import (
    AirQualityOverview,
    DataSourceTier,
    FreshnessStatus,
    HourlyForecastPoint,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_hourly_history(hours: int = 60) -> tuple[datetime, list[HourlyForecastPoint]]:
    now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
    pts: list[HourlyForecastPoint] = []
    start = now - timedelta(hours=30)
    for i in range(hours):
        dt = start + timedelta(hours=i)
        pts.append(
            HourlyForecastPoint(
                timestamp_ist=dt.isoformat(),
                hour_label=dt.strftime("%H:%M"),
                pm25=65.0 + (i % 12) * 2.5,
                pm10=110.0 + (i % 12) * 3.0,
                no2=32.0 + (i % 6) * 1.5,
                temperature_c=26.0 + (i % 8) * 0.6,
                relative_humidity_pct=62.0 - (i % 8) * 1.5,
                wind_speed_kmh=6.5 + (i % 5) * 0.8,
                surface_pressure_hpa=1012.0,
                precipitation_mm=0.0,
                source="open_meteo_cams",
            )
        )
    return now, pts


def test_real_xgboost_artifact_loads_and_runs_actual_inference():
    # Reset cached models to prove deserialization succeeds cleanly from disk artifacts
    pred_mod._MODELS_CACHE = None
    ref_time, hourly = _make_hourly_history(60)
    summary = pred_mod.predict_pm25_horizons(
        city_id="mumbai",
        current_pm25=72.0,
        weather=WeatherSnapshot(temperature_c=27.5, relative_humidity_pct=60.0, wind_speed_kmh=7.0, surface_pressure_hpa=1012.0),
        hourly_points=hourly,
        current_source_tier="cams_model",
        reference_time=ref_time,
    )
    assert "XGBoost" in summary.model_name
    assert summary.horizon_1h_pm25 is not None
    assert summary.horizon_6h_pm25 is not None
    assert summary.horizon_24h_pm25 is not None
    assert summary.horizon_1h_pm25 >= 0.0
    assert summary.horizon_6h_pm25 >= 0.0
    assert summary.horizon_24h_pm25 >= 0.0


def test_runtime_lifespan_health_openapi_iot_disabled_and_restart_persistence(tmp_path, monkeypatch):
    rl_mod._LOCAL_COUNTERS.clear()
    db_file = tmp_path / "data" / "deploy_smoke.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    orig_engine = db_mod._ENGINE
    orig_session = db_mod._SessionLocal
    db_mod._ENGINE = None
    db_mod._SessionLocal = None

    monkeypatch.setattr(main_mod.settings, "app_env", "development")
    monkeypatch.setattr(main_mod.settings, "gemini_api_key", "")
    monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", False)
    monkeypatch.setattr(db_mod.get_settings(), "database_url", db_url, raising=False)

    async def _noop_warm():
        return None

    try:
        with patch.object(db_mod, "get_settings") as mock_db_cfg, patch(
            "app.main.warm_city_caches", side_effect=_noop_warm
        ):
            mock_db_cfg.return_value = type("_Cfg", (), {"database_url": db_url})()

            # Boot #1: lifespan initializes DB, health, OpenAPI, disabled IoT, register, mutate
            with TestClient(main_mod.app) as client:
                r_health = client.get("/api/health")
                assert r_health.status_code == 200
                h_json = r_health.json()
                assert h_json["status"] == "ok"
                assert h_json["gemini_configured"] is False
                assert h_json["iot_ingestion_enabled"] is False

                r_openapi = client.get("/openapi.json")
                assert r_openapi.status_code == 200
                paths = r_openapi.json()["paths"]
                assert "/api/auth/register" in paths
                assert "/api/auth/login" in paths
                assert "/api/routes/compare" in paths

                # IoT remains disabled (503) by default
                r_iot = client.post("/api/iot/indoor", json={"profile_id": "p1", "pm25": 40.0})
                assert r_iot.status_code == 503

                # Deterministic assistant fallback operational when Gemini key is empty
                aq_fixture = AirQualityOverview(
                    city_id="mumbai",
                    city_name="Mumbai",
                    state="Maharashtra",
                    source_tier=DataSourceTier.CAMS_MODEL,
                    freshness=FreshnessStatus.FORECAST,
                    is_ground_measured=False,
                    station=StationMetadata(station_name="CAMS", provider="Open-Meteo"),
                    pollutants=PollutantSet(pm25=75.0),
                    naqi=150,
                    naqi_category="Moderate",
                    naqi_validity_note="Smoke test",
                    weather=WeatherSnapshot(wind_speed_kmh=5.0, inversion_risk="moderate"),
                    ml_forecast={"model_name": "v2.0.0 XGBoost"},
                )
                prof_fixture = default_mumbai_family()
                plan_fixture = generate_clean_air_action_plan(aq_fixture, prof_fixture)
                with patch("app.rag.assistant.get_settings") as mock_rag_cfg:
                    mock_rag_cfg.return_value.gemini_api_key = ""
                    chat_res = asyncio.run(
                        answer_clean_air_question("Should I open windows while cooking?", aq_fixture, plan_fixture, prof_fixture)
                    )
                assert chat_res.used_gemini is False
                assert chat_res.answer_source == "deterministic"

                # Register, update profile with CSRF, log action with CSRF
                reg = client.post(
                    "/api/auth/register",
                    json={"email": "persist@example.com", "password": "StrongDeployPass123!"},
                )
                assert reg.status_code == 200
                uid = reg.json()["user"]["user_id"]
                csrf = reg.json()["csrf_token"]
                prof = reg.json()["profile"]

                upd = client.put(
                    f"/api/profile/{uid}",
                    json={**prof, "household_size": 7},
                    headers={"X-CSRF-Token": csrf},
                )
                assert upd.status_code == 200
                assert upd.json()["household_size"] == 7

                with patch("app.main.get_city_air_quality", return_value=aq_fixture):
                    log_r = client.post(
                        "/api/impact/log",
                        json={
                            "action_id": "metro_transit_swap",
                            "trips_or_occurrences": 3,
                            "distance_km": 10.0,
                            "replaced_mode": "petrol_car",
                            "chosen_mode": "metro",
                        },
                        headers={"X-CSRF-Token": csrf},
                    )
                    assert log_r.status_code == 200
                    assert log_r.json()["actions_completed"] == 3

            # Simulate container restart: dispose SQLAlchemy engine & re-boot against same SQLite DB file
            assert db_file.exists()
            if db_mod._ENGINE is not None:
                db_mod._ENGINE.dispose()
            db_mod._ENGINE = None
            db_mod._SessionLocal = None

            with TestClient(main_mod.app) as client2:
                login_r = client2.post(
                    "/api/auth/login",
                    json={"email": "persist@example.com", "password": "StrongDeployPass123!"},
                )
                assert login_r.status_code == 200
                assert login_r.json()["profile"]["household_size"] == 7
                new_csrf = login_r.json()["csrf_token"]

                with patch("app.main.get_city_air_quality", return_value=aq_fixture):
                    imp_r = client2.get(f"/api/impact/{uid}")
                    assert imp_r.status_code == 200
                    assert imp_r.json()["actions_completed"] == 3

                out_r = client2.post("/api/auth/logout", headers={"X-CSRF-Token": new_csrf})
                assert out_r.status_code == 200
                assert client2.get("/api/auth/me").status_code == 401
    finally:
        if db_mod._ENGINE is not None:
            db_mod._ENGINE.dispose()
        db_mod._ENGINE = orig_engine
        db_mod._SessionLocal = orig_session


def test_production_configuration_validation_fails_closed(monkeypatch):
    monkeypatch.setattr(main_mod.settings, "app_env", "production")

    # SameSite=None without Secure must fail
    monkeypatch.setattr(main_mod.settings, "session_cookie_samesite", "none")
    monkeypatch.setattr(main_mod.settings, "session_cookie_secure", False)
    with pytest.raises(RuntimeError, match="SESSION_COOKIE_SECURE"):
        main_mod._validate_production_configuration()

    # Reset cookie settings, test IoT enabled without token
    monkeypatch.setattr(main_mod.settings, "session_cookie_samesite", "lax")
    monkeypatch.setattr(main_mod.settings, "session_cookie_secure", True)
    monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", True)
    monkeypatch.setattr(main_mod.settings, "iot_device_token", " ")
    with pytest.raises(RuntimeError, match="IOT_DEVICE_TOKEN"):
        main_mod._validate_production_configuration()

    # Reset IoT, test wildcard-only CORS
    monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", False)
    monkeypatch.setattr(main_mod.settings, "allowed_frontend_origins", "*")
    monkeypatch.setattr(main_mod.settings, "frontend_origin", "")
    with pytest.raises(RuntimeError, match="CORS"):
        main_mod._validate_production_configuration()


def test_deployment_manifests_and_docker_security_invariants():
    backend_df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    frontend_df = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    compose_txt = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    dockerignore_txt = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    req_txt = (REPO_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    nginx_txt = (REPO_ROOT / "nginx" / "nginx.conf").read_text(encoding="utf-8")

    # Backend Dockerfile checks
    assert "python:3.12-slim" in backend_df
    assert "libgomp1" in backend_df
    assert "USER appuser" in backend_df
    assert "HEALTHCHECK" in backend_df
    assert "UVICORN_WORKERS:-1" in backend_df

    # Production requirements exclude pytest; xgboost pinned
    assert "pytest" not in req_txt
    assert "xgboost-cpu==3.4.1" in req_txt
    assert "argon2-cffi" in req_txt

    # .dockerignore excludes secrets, local dbs, venvs, tests, node_modules
    for expected in (".env", ".venv/", "backend/tests/", "data/*.db", "frontend/node_modules/", ".git/"):
        assert expected in dockerignore_txt

    # Compose mounts persistent /app/data and read-only /app/ml_artifacts
    assert "./data:/app/data" in compose_txt
    assert "./ml_artifacts:/app/ml_artifacts:ro" in compose_txt
    assert "service_healthy" in compose_txt

    # Frontend Dockerfile builds with npm ci and relative API base URL for Nginx
    assert "npm ci" in frontend_df
    assert "VITE_API_BASE_URL" in frontend_df
    assert (REPO_ROOT / "frontend" / "package-lock.json").exists()

    # Nginx forwards API traffic and proxy headers
    assert "location /api/" in nginx_txt
    assert "proxy_set_header X-Forwarded-For" in nginx_txt
    assert "proxy_set_header X-Forwarded-Proto" in nginx_txt
