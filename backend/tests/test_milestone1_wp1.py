"""Regression tests for Milestone 1 Work Package 1: WAQI gas-unit exclusion and IoT security/validation."""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import app.main as main_mod
from app.data_providers.validator import IST
from app.data_providers.waqi_client import _epa_aqi_to_conc, fetch_waqi_regional_bounds, fetch_waqi_station
from app.db.database import IoTIndoorRow, _session, get_latest_iot_pm25, init_db
from app.engines.naqi import compute_cpcb_naqi
from app.schemas import (
    AirQualityOverview,
    CleanAirActionPlan,
    DataSourceTier,
    FreshnessStatus,
    HouseholdProfile,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


# ---------------------------------------------------------------------------
# A. WAQI Gaseous Unit Correction & Non-Finite Input Tests
# ---------------------------------------------------------------------------

def test_waqi_epa_aqi_to_conc_validation_and_inversion():
    # Valid PM2.5 / PM10 inversions
    assert _epa_aqi_to_conc(50, ((0, 50, 0.0, 12.0),)) == 12.0
    assert _epa_aqi_to_conc(0, ((0, 50, 0.0, 12.0),)) == 0.0
    # Negative and non-finite values rejected cleanly
    assert _epa_aqi_to_conc(-5, ((0, 50, 0.0, 12.0),)) is None
    assert _epa_aqi_to_conc(float("nan"), ((0, 50, 0.0, 12.0),)) is None
    assert _epa_aqi_to_conc(float("inf"), ((0, 50, 0.0, 12.0),)) is None
    assert _epa_aqi_to_conc(float("-inf"), ((0, 50, 0.0, 12.0),)) is None


def test_waqi_excludes_unverified_gases_and_preserves_min_pollutants():
    now_iso = datetime.now(IST).isoformat()
    sample_payload = {
        "status": "ok",
        "data": {
            "idx": 1234,
            "aqi": 152,
            "time": {"iso": now_iso},
            "city": {"name": "Mumbai Test Station", "geo": [19.076, 72.8777]},
            "iaqi": {
                "pm25": {"v": 152},  # -> ~57.4 ug/m3
                "pm10": {"v": 85},   # -> ~122.4 ug/m3
                "no2": {"v": 50},    # Must NOT be treated as 50 ug/m3
                "so2": {"v": 40},    # Must NOT be treated as 40 ug/m3
                "o3": {"v": 60},     # Must NOT be treated as 60 ug/m3
                "co": {"v": 30},     # Must NOT become 30 * 0.1 = 3.0 mg/m3
            },
        },
    }

    class _FakeResp:
        status_code = 200

        def json(self):
            return sample_payload

    class _FakeClient:
        async def get(self, *_args, **_kwargs):
            return _FakeResp()

    async def _run():
        with patch("app.data_providers.waqi_client.get_http_client", return_value=_FakeClient()):
            return await fetch_waqi_station(19.076, 72.8777, "dummy-waqi-key")

    result = asyncio.run(_run())
    assert result is not None
    station, pollutants, _ts, _freshness, _age, flags = result

    assert station.provider == "WAQI / AQICN"
    assert pollutants.pm25 is not None and 55.0 <= pollutants.pm25 <= 60.0
    assert pollutants.pm10 is not None and 120.0 <= pollutants.pm10 <= 125.0
    # Unverified gaseous pollutants must be excluded (None), never raw iaqi or 0.1*co
    assert pollutants.no2 is None
    assert pollutants.so2 is None
    assert pollutants.o3 is None
    assert pollutants.co is None

    # Disclosures present in validation flags
    joined_flags = " ".join(flags)
    assert "excluded" in joined_flags.lower()
    assert "NO2" in joined_flags and "CO" in joined_flags
    assert "US-EPA overall AQI=152" in joined_flags

    # Downstream CPCB NAQI must return Unavailable with only 2 verified pollutants (no fabrication)
    naqi, cat, prom, _subs, note = compute_cpcb_naqi(pollutants.model_dump(), enforce_min_pollutants=True)
    assert naqi is None
    assert cat == "Unavailable"
    assert prom is None
    assert "at least 3 pollutants" in note


def test_waqi_rejects_negative_and_nonfinite_aqi_feeds():
    now_iso = datetime.now(IST).isoformat()
    bad_payload = {
        "status": "ok",
        "data": {
            "idx": 999,
            "aqi": -10,
            "time": {"iso": now_iso},
            "city": {"name": "Bad WAQI Feed", "geo": [19.076, 72.8777]},
            "iaqi": {
                "pm25": {"v": -5},
                "pm10": {"v": float("nan")},
                "no2": {"v": 45},  # Only gas present -> must NOT fabricate a station reading
            },
        },
    }
    bounds_payload = {
        "status": "ok",
        "data": [
            {"uid": 1, "aqi": "-10", "lat": 19.1, "lon": 72.8, "station": {"name": "Neg", "time": now_iso}},
            {"uid": 2, "aqi": "NaN", "lat": 19.1, "lon": 72.8, "station": {"name": "Nan", "time": now_iso}},
            {"uid": 3, "aqi": "50", "lat": 19.1, "lon": 72.8, "station": {"name": "Ok", "time": now_iso}},
        ],
    }

    class _FakeResp:
        def __init__(self, body):
            self._body = body
            self.status_code = 200

        def json(self):
            return self._body

    class _FakeClient:
        async def get(self, url, **_kwargs):
            if "map/bounds" in url:
                return _FakeResp(bounds_payload)
            return _FakeResp(bad_payload)

    async def _run():
        with patch("app.data_providers.waqi_client.get_http_client", return_value=_FakeClient()):
            st = await fetch_waqi_station(19.076, 72.8777, "dummy-waqi-key")
            bd = await fetch_waqi_regional_bounds(19.076, 72.8777, "dummy-waqi-key")
            return st, bd

    st_res, bd_res = asyncio.run(_run())
    assert st_res is None
    assert len(bd_res) == 1
    assert bd_res[0].station_name == "Ok"
    assert bd_res[0].pm25 == 12.0


# ---------------------------------------------------------------------------
# B. IoT Ingestion Security & Strict Input Validation Tests
# ---------------------------------------------------------------------------

def test_iot_auth_disabled_misconfigured_and_token_checks(monkeypatch, caplog):
    client = TestClient(main_mod.app)
    valid_payload = {"profile_id": "test_iot_auth_profile", "pm25": 42.5}

    # 1. Disabled ingestion -> 503
    monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", False)
    monkeypatch.setattr(main_mod.settings, "iot_device_token", "super-secret-device-token")
    res_disabled = client.post("/api/iot/indoor", json=valid_payload)
    assert res_disabled.status_code == 503

    # 2. Enabled ingestion without configured token -> 503 + safe config error log (no secret logged)
    monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", True)
    monkeypatch.setattr(main_mod.settings, "iot_device_token", "   ")
    with caplog.at_level(logging.ERROR, logger="app.main"):
        res_unconf = client.post(
            "/api/iot/indoor",
            json=valid_payload,
            headers={"Authorization": "Bearer super-secret-device-token"},
        )
    assert res_unconf.status_code == 503
    assert "IOT_DEVICE_TOKEN" in caplog.text
    assert "super-secret-device-token" not in caplog.text

    # 3. Missing token -> 401
    secret = "esp32-prod-token-9f8e7d"
    monkeypatch.setattr(main_mod.settings, "iot_device_token", secret)
    res_missing = client.post("/api/iot/indoor", json=valid_payload)
    assert res_missing.status_code == 401

    # 4. Incorrect token (Bearer and X-Device-Token) -> 401
    res_wrong_bearer = client.post(
        "/api/iot/indoor",
        json=valid_payload,
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert res_wrong_bearer.status_code == 401
    res_wrong_hdr = client.post(
        "/api/iot/indoor",
        json=valid_payload,
        headers={"X-Device-Token": "wrong-token"},
    )
    assert res_wrong_hdr.status_code == 401

    # 5. Valid Bearer and X-Device-Token -> 200 recorded
    with patch("app.main.save_iot_reading") as mock_save:
        res_ok_bearer = client.post(
            "/api/iot/indoor",
            json={"profile_id": "test_iot_auth_profile", "pm25": 42.5, "co2_ppm": 650.0, "temperature_c": 26.5, "humidity_pct": 55.0},
            headers={"Authorization": f"Bearer {secret}"},
        )
        res_ok_hdr = client.post(
            "/api/iot/indoor",
            json=valid_payload,
            headers={"X-Device-Token": secret},
        )
    assert res_ok_bearer.status_code == 200
    assert res_ok_bearer.json()["status"] == "recorded"
    assert res_ok_hdr.status_code == 200
    assert mock_save.call_count == 2


def test_iot_input_validation_rejects_invalid_and_nonfinite_payloads(monkeypatch):
    client = TestClient(main_mod.app)
    secret = "esp32-validation-token"
    monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", True)
    monkeypatch.setattr(main_mod.settings, "iot_device_token", secret)
    headers = {"X-Device-Token": secret}

    invalid_bodies = [
        '{"profile_id": "p1", "pm25": -1.0}',
        '{"profile_id": "p1", "pm25": 2500.0}',
        '{"profile_id": "p1", "pm25": NaN}',
        '{"profile_id": "p1", "pm25": Infinity}',
        '{"profile_id": "p1", "pm25": -Infinity}',
        '{"profile_id": "p1", "pm25": true}',
        '{"profile_id": "p1", "pm25": 30.0, "co2_ppm": -10}',
        '{"profile_id": "p1", "pm25": 30.0, "co2_ppm": NaN}',
        '{"profile_id": "p1", "pm25": 30.0, "temperature_c": -50}',
        '{"profile_id": "p1", "pm25": 30.0, "temperature_c": Infinity}',
        '{"profile_id": "p1", "pm25": 30.0, "humidity_pct": 105}',
        '{"profile_id": "p1", "pm25": 30.0, "humidity_pct": -1}',
        '{"profile_id": "", "pm25": 30.0}',
        '{"profile_id": "   ", "pm25": 30.0}',
        '{"profile_id": "' + ("x" * 65) + '", "pm25": 30.0}',
        '{"profile_id": "bad/id", "pm25": 30.0}',
    ]
    with patch("app.main.save_iot_reading") as mock_save:
        for raw_json in invalid_bodies:
            res = client.post(
                "/api/iot/indoor",
                content=raw_json,
                headers={**headers, "Content-Type": "application/json"},
            )
            assert res.status_code == 422, f"Expected 422 for {raw_json}, got {res.status_code}: {res.text}"
        assert mock_save.call_count == 0


def test_legacy_corrupt_iot_db_rows_do_not_crash_action_plan_or_chat(monkeypatch):
    # Ensure defensive read validation ignores legacy negative/Inf/out-of-range/NaN rows without crashing endpoints
    init_db()
    test_pid = "test_legacy_corrupt_iot"

    for bad_val in (-15.0, float("inf"), float("-inf"), 9999.0):
        with _session() as db:
            db.query(IoTIndoorRow).filter(IoTIndoorRow.profile_id == test_pid).delete()
            db.add(IoTIndoorRow(profile_id=test_pid, pm25=bad_val))
            db.commit()

        assert get_latest_iot_pm25(test_pid) is None

        client = TestClient(main_mod.app)
        fake_aq = AirQualityOverview(
            city_id="mumbai",
            city_name="Mumbai",
            state="Maharashtra",
            source_tier=DataSourceTier.CAMS_MODEL,
            freshness=FreshnessStatus.FORECAST,
            is_ground_measured=False,
            station=StationMetadata(station_name="Test", provider="Test"),
            pollutants=PollutantSet(pm25=75.0, pm10=120.0, no2=40.0),
            naqi=150,
            naqi_category="Moderate",
            naqi_validity_note="Test fixture",
            weather=WeatherSnapshot(),
            ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
        )

        async def _fake_resolve(*_args, **_kwargs):
            return fake_aq

        prof = HouseholdProfile(profile_id=test_pid, city_id="mumbai")
        with patch("app.main._resolve_aq", side_effect=_fake_resolve), patch(
            "app.main.load_profile", return_value=prof
        ):
            r_plan = client.post("/api/action-plan", json={"city_id": "mumbai", "profile": prof.model_dump()})
            r_chat = client.post(
                "/api/chat",
                json={"city_id": "mumbai", "question": "Should I open windows?", "profile": prof.model_dump()},
            )
        assert r_plan.status_code == 200
        assert r_plan.json()["indoor_assessment"]["is_sensor_measured"] is False
        assert r_chat.status_code == 200

    # Also test NaN (stored in Postgres or non-SQLite backends) via row-level read guard
    class _FakeRow:
        id = 999
        pm25 = float("nan")

    class _FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def query(self, *_args):
            return self

        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def first(self):
            return _FakeRow()

    with patch("app.db.database._session", return_value=_FakeSession()):
        assert get_latest_iot_pm25(test_pid) is None

    # Clean up temporary test rows
    with _session() as db:
        db.query(IoTIndoorRow).filter(IoTIndoorRow.profile_id == test_pid).delete()
        db.commit()


def test_frontend_does_not_embed_iot_secret_or_post_iot():
    repo_root = Path(__file__).resolve().parents[2]
    src_dir = repo_root / "frontend" / "src"
    for path in src_dir.rglob("*"):
        if path.suffix in {".js", ".jsx", ".ts", ".tsx"}:
            text = path.read_text(encoding="utf-8")
            assert "IOT_DEVICE_TOKEN" not in text
            assert "X-Device-Token" not in text
            assert "/api/iot/indoor" not in text or path.name == "IndoorScreen.jsx"
            if path.name == "api.js":
                assert "/api/iot/indoor" not in text
