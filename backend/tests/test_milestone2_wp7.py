"""Comprehensive authentication, session, CSRF, rate-limit, and two-user IDOR tests for WP7."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

import app.auth as auth_mod
import app.db.database as db_mod
import app.main as main_mod
import app.rate_limit as rl_mod
from app.engines.routine_planner import default_mumbai_family
from app.schemas import (
    ActionLogInput,
    AirQualityOverview,
    DataSourceTier,
    FreshnessStatus,
    HouseholdProfile,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


@contextmanager
def _isolated_auth_db(tmp_path):
    rl_mod._LOCAL_COUNTERS.clear()
    db_file = tmp_path / "test_wp7_auth.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    orig_engine = db_mod._ENGINE
    orig_session = db_mod._SessionLocal
    db_mod._ENGINE = None
    db_mod._SessionLocal = None

    with patch.object(db_mod, "get_settings") as mock_get_settings:
        fake_cfg = type("_Cfg", (), {"database_url": db_url})()
        mock_get_settings.return_value = fake_cfg
        db_mod.init_db()
        try:
            yield db_mod
        finally:
            if db_mod._ENGINE is not None:
                db_mod._ENGINE.dispose()
            db_mod._ENGINE = orig_engine
            db_mod._SessionLocal = orig_session


def _fake_aq(*_args, **_kwargs) -> AirQualityOverview:
    return AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.CAMS_MODEL,
        freshness=FreshnessStatus.FORECAST,
        is_ground_measured=False,
        station=StationMetadata(station_name="Test", provider="Test"),
        pollutants=PollutantSet(pm25=80.0),
        naqi=160,
        naqi_category="Moderate",
        naqi_validity_note="Test fixture",
        weather=WeatherSnapshot(),
        ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
    )


def _register(client: TestClient, email: str, password: str = "StrongPass123!", display_name: str = "User"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )


# ---------------------------------------------------------------------------
# 1. Registration, Password Hashing, Login & Session Lifecycle (Tests 1-12)
# ---------------------------------------------------------------------------

def test_register_duplicate_argon2_hashing_cookie_attributes_and_me(tmp_path, caplog):
    with _isolated_auth_db(tmp_path):
        client = TestClient(main_mod.app)
        secret_pw = "MySecretPassw0rd!"

        # Short password rejected (<12 chars)
        r_short = _register(client, "alice@example.com", "shortpass")
        assert r_short.status_code == 422

        with caplog.at_level(logging.INFO):
            r_reg = _register(client, "  Alice@Example.COM ", secret_pw, "Alice")
        assert r_reg.status_code == 200
        body = r_reg.json()
        assert body["authenticated"] is True
        assert body["user"]["email"] == "alice@example.com"
        assert body["profile"]["profile_id"] == body["user"]["user_id"]
        assert body["profile"]["profile_id"] != "default_mumbai_family"
        assert body["csrf_token"]
        assert "password_hash" not in body["user"]

        # Cookie security attributes verified in Set-Cookie header
        set_cookie = r_reg.headers.get("set-cookie", "")
        assert f"{main_mod.settings.session_cookie_name}=" in set_cookie
        assert "httponly" in set_cookie.lower()
        assert "samesite=lax" in set_cookie.lower()
        assert "path=/" in set_cookie.lower()
        raw_cookie = client.cookies.get(main_mod.settings.session_cookie_name)
        assert raw_cookie

        # DB stores Argon2id hash & SHA-256 session hash only (no plaintext password or raw token)
        with db_mod._session() as db:
            u = db.query(db_mod.UserRow).filter(db_mod.UserRow.email == "alice@example.com").one()
            assert u.password_hash.startswith("$argon2id$")
            assert secret_pw not in u.password_hash
            s = db.query(db_mod.SessionRow).filter(db_mod.SessionRow.user_id == u.id).one()
            assert s.token_hash != raw_cookie
            assert s.token_hash == auth_mod.hash_session_token(raw_cookie)
        assert secret_pw not in caplog.text
        assert raw_cookie not in caplog.text

        # Duplicate email rejected (case/whitespace normalized)
        r_dup = _register(client, "alice@example.com", "AnotherStrongPass123!")
        assert r_dup.status_code == 409

        # /api/auth/me restores session cleanly
        r_me = client.get("/api/auth/me")
        assert r_me.status_code == 200
        assert r_me.json()["user"]["user_id"] == body["user"]["user_id"]


def test_login_rotation_invalid_credentials_inactive_and_rate_limit(tmp_path):
    with _isolated_auth_db(tmp_path):
        c1 = TestClient(main_mod.app)
        r_reg = _register(c1, "bob@example.com", "BobStrongPass123!")
        assert r_reg.status_code == 200
        old_token = c1.cookies.get(main_mod.settings.session_cookie_name)
        old_csrf = r_reg.json()["csrf_token"]

        # Login rotates session and revokes previous token
        r_login = c1.post("/api/auth/login", json={"email": "BOB@example.com", "password": "BobStrongPass123!"})
        assert r_login.status_code == 200
        new_token = c1.cookies.get(main_mod.settings.session_cookie_name)
        assert new_token and new_token != old_token
        assert r_login.json()["csrf_token"] != old_csrf
        assert auth_mod.validate_session_token(old_token) is None

        # Generic 401 on wrong password AND unknown email (must not reveal existence)
        c2 = TestClient(main_mod.app)
        r_bad_pw = c2.post("/api/auth/login", json={"email": "bob@example.com", "password": "WrongPassword123"})
        r_unknown = c2.post("/api/auth/login", json={"email": "nobody@example.com", "password": "WrongPassword123"})
        assert r_bad_pw.status_code == 401
        assert r_unknown.status_code == 401
        assert r_bad_pw.json()["detail"] == r_unknown.json()["detail"]

        # Rate-limit kicks in after configured failed attempts with Retry-After, no permanent lockout
        c_rl = TestClient(main_mod.app)
        orig_limit = main_mod.settings.auth_login_rate_limit_per_15m
        main_mod.settings.auth_login_rate_limit_per_15m = 3
        try:
            for _ in range(3):
                assert c_rl.post("/api/auth/login", json={"email": "ratelim@example.com", "password": "bad"}).status_code == 401
            r_429 = c_rl.post("/api/auth/login", json={"email": "ratelim@example.com", "password": "bad"})
            assert r_429.status_code == 429
            assert "Retry-After" in r_429.headers
        finally:
            main_mod.settings.auth_login_rate_limit_per_15m = orig_limit

        # Inactive user rejected on login and session check
        with db_mod._session() as db:
            u = db.query(db_mod.UserRow).filter(db_mod.UserRow.email == "bob@example.com").one()
            u.is_active = False
            db.commit()
        assert c1.get("/api/auth/me").status_code == 401
        assert c1.post("/api/auth/login", json={"email": "bob@example.com", "password": "BobStrongPass123!"}).status_code == 401


def test_session_expiry_and_logout_revocation(tmp_path):
    with _isolated_auth_db(tmp_path):
        client = TestClient(main_mod.app)
        reg = _register(client, "carol@example.com", "CarolStrongPass123!")
        assert reg.status_code == 200
        csrf = reg.json()["csrf_token"]
        uid = reg.json()["user"]["user_id"]

        # Logout requires CSRF token; without CSRF -> 403
        assert client.post("/api/auth/logout").status_code == 403

        # Logout with valid CSRF revokes session and clears cookie
        r_out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
        assert r_out.status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert client.get(f"/api/profile/{uid}").status_code == 401

        # Re-login and force session expiry in DB -> must reject with 401
        r_in = client.post("/api/auth/login", json={"email": "carol@example.com", "password": "CarolStrongPass123!"})
        assert r_in.status_code == 200
        with db_mod._session() as db:
            sess = db.query(db_mod.SessionRow).filter(db_mod.SessionRow.user_id == uid, db_mod.SessionRow.revoked_at.is_(None)).one()
            sess.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        assert client.get("/api/auth/me").status_code == 401
        assert client.get(f"/api/profile/{uid}").status_code == 401


# ---------------------------------------------------------------------------
# 2. CSRF Enforcement & Two-User IDOR Prevention (Tests 13-24)
# ---------------------------------------------------------------------------

def test_csrf_and_two_user_ownership_isolation_across_profile_impact_and_community(tmp_path):
    with _isolated_auth_db(tmp_path):
        client_a = TestClient(main_mod.app)
        client_b = TestClient(main_mod.app)

        reg_a = _register(client_a, "usera@example.com", "UserAStrongPass123!", "User A")
        reg_b = _register(client_b, "userb@example.com", "UserBStrongPass123!", "User B")
        assert reg_a.status_code == 200
        assert reg_b.status_code == 200

        uid_a = reg_a.json()["user"]["user_id"]
        csrf_a = reg_a.json()["csrf_token"]
        prof_a = reg_a.json()["profile"]

        uid_b = reg_b.json()["user"]["user_id"]
        csrf_b = reg_b.json()["csrf_token"]
        prof_b = reg_b.json()["profile"]
        assert uid_a != uid_b

        # CSRF checks on User A mutations
        assert client_a.put(f"/api/profile/{uid_a}", json={**prof_a, "household_size": 5}).status_code == 403
        assert client_a.put(
            f"/api/profile/{uid_a}",
            json={**prof_a, "household_size": 5},
            headers={"X-CSRF-Token": "wrong-csrf"},
        ).status_code == 403
        # CSRF token alone without session cookie is 401
        anon = TestClient(main_mod.app)
        assert anon.put(
            f"/api/profile/{uid_a}",
            json={**prof_a, "household_size": 5},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code == 401

        # Valid session + valid CSRF updates User A's profile cleanly
        r_upd_a = client_a.put(
            f"/api/profile/{uid_a}",
            json={**prof_a, "household_size": 6, "city_id": "pune"},
            headers={"X-CSRF-Token": csrf_a},
        )
        assert r_upd_a.status_code == 200
        assert r_upd_a.json()["household_size"] == 6

        # User A CANNOT read or update User B's profile
        assert client_a.get(f"/api/profile/{uid_b}").status_code == 403
        assert client_a.put(
            f"/api/profile/{uid_b}",
            json={**prof_b, "household_size": 9},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code == 403
        assert client_a.put(
            f"/api/profile/{uid_a}",
            json={**prof_a, "profile_id": uid_b, "household_size": 9},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code == 403

        # User B logs and reads their own impact cleanly (CSRF required on POST & DELETE)
        with patch("app.main.get_city_air_quality", side_effect=_fake_aq):
            assert client_b.post(
                "/api/impact/log",
                json={"action_id": "metro_transit_swap", "trips_or_occurrences": 2, "distance_km": 10.0, "replaced_mode": "petrol_car", "chosen_mode": "metro"},
            ).status_code == 403

            r_log_b = client_b.post(
                "/api/impact/log",
                json={"action_id": "metro_transit_swap", "trips_or_occurrences": 2, "distance_km": 10.0, "replaced_mode": "petrol_car", "chosen_mode": "metro"},
                headers={"X-CSRF-Token": csrf_b},
            )
            assert r_log_b.status_code == 200
            assert r_log_b.json()["actions_completed"] == 2

            # User A cannot log against, read, or delete User B's impact history
            assert client_a.post(
                "/api/impact/log",
                json={"profile_id": uid_b, "action_id": "certified_hepa_monitor", "trips_or_occurrences": 1, "duration_minutes": 30},
                headers={"X-CSRF-Token": csrf_a},
            ).status_code == 403
            assert client_a.get(f"/api/impact/{uid_b}").status_code == 403
            assert client_a.delete(f"/api/impact/{uid_b}", headers={"X-CSRF-Token": csrf_a}).status_code == 403

        # User B's impact record still intact
        with patch("app.main.get_city_air_quality", side_effect=_fake_aq):
            assert client_b.get(f"/api/impact/{uid_b}").json()["actions_completed"] == 2

        # Community post enforces CSRF + derives server author without leaking private info
        assert client_a.post(
            "/api/community",
            json={"city_id": "mumbai", "neighborhood": "Bandra", "observation_type": "traffic_idling"},
        ).status_code == 403
        r_comm = client_a.post(
            "/api/community",
            json={"city_id": "mumbai", "neighborhood": "Bandra", "observation_type": "traffic_idling"},
            headers={"X-CSRF-Token": csrf_a},
        )
        assert r_comm.status_code == 200
        assert r_comm.json()["author_verified"] is True
        assert "usera@example.com" not in str(r_comm.json())
        assert uid_a not in str(r_comm.json())


def test_tokens_iot_and_bearer_cannot_masquerade_as_user_session(tmp_path, monkeypatch):
    with _isolated_auth_db(tmp_path):
        client = TestClient(main_mod.app)
        monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", True)
        monkeypatch.setattr(main_mod.settings, "iot_device_token", "esp32-only-secret")

        # IoT device token works on /api/iot/indoor
        r_iot = client.post(
            "/api/iot/indoor",
            json={"profile_id": "device_room_1", "pm25": 44.0},
            headers={"X-Device-Token": "esp32-only-secret"},
        )
        assert r_iot.status_code == 200

        # Neither IoT device token nor arbitrary Bearer tokens authenticate as users
        for hdrs in (
            {"Authorization": "Bearer esp32-only-secret"},
            {"X-Device-Token": "esp32-only-secret"},
            {"Authorization": "Bearer arbitrary-fake-jwt"},
        ):
            assert client.get("/api/auth/me", headers=hdrs).status_code == 401
            assert client.post("/api/community", json={"city_id": "mumbai", "neighborhood": "Andheri", "observation_type": "traffic_idling"}, headers=hdrs).status_code == 401


# ---------------------------------------------------------------------------
# 3. Migration & Legacy Data Isolation + Production Cookie Config (Tests 25-28)
# ---------------------------------------------------------------------------

def test_legacy_unowned_records_preserved_and_inaccessible_to_new_users(tmp_path):
    rl_mod._LOCAL_COUNTERS.clear()
    db_file = tmp_path / "legacy_wp7.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE household_profiles (profile_id VARCHAR(64) PRIMARY KEY, payload_json TEXT NOT NULL, updated_at DATETIME)")
        )
        legacy_prof = default_mumbai_family().model_copy(update={"household_size": 7})
        conn.execute(
            text("INSERT INTO household_profiles (profile_id, payload_json) VALUES (:pid, :pj)"),
            {"pid": "default_mumbai_family", "pj": legacy_prof.model_dump_json()},
        )
        conn.execute(
            text("CREATE TABLE community_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, city_id VARCHAR(32) NOT NULL, neighborhood VARCHAR(120) NOT NULL, observation_type VARCHAR(64) NOT NULL, severity VARCHAR(32), note TEXT, created_at DATETIME)")
        )
        conn.execute(
            text("INSERT INTO community_reports (city_id, neighborhood, observation_type, severity, note) VALUES ('mumbai', 'Legacy Gate', 'traffic_idling', 'high', 'old')")
        )
    engine.dispose()

    orig_engine = db_mod._ENGINE
    orig_session = db_mod._SessionLocal
    db_mod._ENGINE = None
    db_mod._SessionLocal = None
    try:
        with patch.object(db_mod, "get_settings") as mock_cfg:
            mock_cfg.return_value = type("_Cfg", (), {"database_url": f"sqlite:///{db_file.as_posix()}"})()
            db_mod.init_db()
            cols = {c["name"] for c in inspect(db_mod._ENGINE).get_columns("household_profiles")}
            assert "owner_user_id" in cols

            client = TestClient(main_mod.app)
            # Legacy public community read remains intact
            comm = client.get("/api/community/mumbai")
            assert comm.status_code == 200
            assert len(comm.json()["reports"]) == 1
            assert comm.json()["reports"][0]["author_verified"] is False

            # New user cannot access legacy 'default_mumbai_family' profile or impact
            reg = _register(client, "newuser@example.com", "NewUserStrongPass123!")
            assert reg.status_code == 200
            assert reg.json()["profile"]["household_size"] == 4  # fresh profile, not legacy 7
            assert client.get("/api/profile/default_mumbai_family").status_code == 403
            assert client.get("/api/impact/default_mumbai_family").status_code == 403
            # Legacy DB row preserved untouched with owner_user_id NULL
            with db_mod._session() as db:
                row = db.get(db_mod.ProfileRow, "default_mumbai_family")
                assert row is not None
                assert row.owner_user_id is None
    finally:
        if db_mod._ENGINE is not None:
            db_mod._ENGINE.dispose()
        db_mod._ENGINE = orig_engine
        db_mod._SessionLocal = orig_session


def test_production_cookie_secure_flag_and_cors_never_wildcard(monkeypatch):
    monkeypatch.setattr(main_mod.settings, "app_env", "production")
    monkeypatch.setattr(main_mod.settings, "session_cookie_secure", None)
    assert auth_mod.is_cookie_secure(main_mod.settings) is True

    monkeypatch.setattr(main_mod.settings, "allowed_frontend_origins", "*,https://app.vayumitra.in")
    origins = main_mod._resolve_cors_origins()
    assert "*" not in origins
    assert "https://app.vayumitra.in" in origins


def test_google_sign_in_config_verification_and_account_conflict(tmp_path, monkeypatch):
    with _isolated_auth_db(tmp_path):
        client = TestClient(main_mod.app)

        # Unconfigured state exposes enabled=False and rejects login cleanly
        monkeypatch.setattr(main_mod.settings, "google_client_id", "")
        cfg_off = client.get("/api/auth/google/config")
        assert cfg_off.status_code == 200
        assert cfg_off.json() == {"enabled": False, "client_id": ""}

        no_cfg = client.post("/api/auth/google", json={"credential": "x" * 30})
        assert no_cfg.status_code == 503

        # Configured client_id
        monkeypatch.setattr(main_mod.settings, "google_client_id", "test-google-client-id.apps.googleusercontent.com")
        cfg_on = client.get("/api/auth/google/config")
        assert cfg_on.status_code == 200
        assert cfg_on.json() == {
            "enabled": True,
            "client_id": "test-google-client-id.apps.googleusercontent.com",
        }

        # Reject unverified email claim
        with patch("google.oauth2.id_token.verify_oauth2_token") as mock_verify:
            mock_verify.return_value = {
                "iss": "https://accounts.google.com",
                "sub": "google-sub-unverified",
                "email": "unverified@gmail.com",
                "email_verified": False,
                "name": "Unverified User",
            }
            bad = client.post("/api/auth/google", json={"credential": "header.payload.signature"})
            assert bad.status_code == 401

        # Valid Google Sign-In provisions account, owned profile, cookie, and CSRF token
        with patch("google.oauth2.id_token.verify_oauth2_token") as mock_verify:
            mock_verify.return_value = {
                "iss": "https://accounts.google.com",
                "sub": "google-sub-12345",
                "email": "GoogleUser@Gmail.com",
                "email_verified": True,
                "name": "Nidhi Vekhande",
            }
            ok1 = client.post("/api/auth/google", json={"credential": "header.payload.signature1"})
            assert ok1.status_code == 200
            body1 = ok1.json()
            assert body1["authenticated"] is True
            assert body1["user"]["email"] == "googleuser@gmail.com"
            assert body1["user"]["display_name"] == "Nidhi Vekhande"
            assert body1["profile"]["profile_id"] == body1["user"]["user_id"]
            assert body1["csrf_token"]
            assert main_mod.settings.session_cookie_name in ok1.cookies

            # Subsequent /api/auth/me works via cookie
            me = client.get("/api/auth/me")
            assert me.status_code == 200
            assert me.json()["user"]["user_id"] == body1["user"]["user_id"]

            # Local password login cannot hijack Google-only account
            local_try = client.post("/api/auth/login", json={"email": "googleuser@gmail.com", "password": "!google-oauth-only"})
            assert local_try.status_code == 401

            # Second Google Sign-In with same sub returns the exact same user_id
            ok2 = client.post("/api/auth/google", json={"credential": "header.payload.signature2"})
            assert ok2.status_code == 200
            assert ok2.json()["user"]["user_id"] == body1["user"]["user_id"]

        # Existing local password account cannot be overwritten/merged via Google email match
        reg_local = _register(client, "localonly@example.com", "LocalStrongPassword123!")
        assert reg_local.status_code == 200
        with patch("google.oauth2.id_token.verify_oauth2_token") as mock_verify:
            mock_verify.return_value = {
                "iss": "accounts.google.com",
                "sub": "google-sub-other",
                "email": "localonly@example.com",
                "email_verified": True,
                "name": "Collision Attempt",
            }
            conflict = client.post("/api/auth/google", json={"credential": "header.payload.signature3"})
            assert conflict.status_code == 409
