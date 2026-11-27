"""Security and authorization tests for Milestone 1 Work Package 4 (mutation endpoints & IDOR prevention)."""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.db.database as db_mod
import app.main as main_mod
from app.schemas import HouseholdProfile


@contextmanager
def _isolated_sqlite_db(tmp_path):
    db_file = tmp_path / "test_wp4_isolated.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db_mod.Base.metadata.create_all(bind=engine)

    with patch.object(db_mod, "_ENGINE", engine), patch.object(db_mod, "_SessionLocal", SessionLocal):
        try:
            yield db_mod
        finally:
            engine.dispose()


def _profile_payload(profile_id: str, city_id: str = "mumbai", size: int = 4) -> dict:
    return HouseholdProfile(profile_id=profile_id, city_id=city_id, household_size=size).model_dump()


# ---------------------------------------------------------------------------
# 1. Fail-Closed Default Behavior (No Auth Provider Configured)
# ---------------------------------------------------------------------------

def test_mutations_fail_closed_without_auth_and_reject_arbitrary_or_iot_tokens(tmp_path, monkeypatch):
    with _isolated_sqlite_db(tmp_path):
        client = TestClient(main_mod.app)
        monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", True)
        monkeypatch.setattr(main_mod.settings, "iot_device_token", "esp32-device-secret-only")

        iot_headers = {"Authorization": "Bearer esp32-device-secret-only"}
        arbitrary_headers = {"Authorization": "Bearer arbitrary-fake-token"}

        # 1. Profile PUT fails closed (unauthenticated, arbitrary Bearer, and IoT device token)
        for hdrs in ({}, arbitrary_headers, iot_headers):
            r_prof = client.put("/api/profile/user_a", json=_profile_payload("user_a"), headers=hdrs)
            assert r_prof.status_code == 401

        # 2. Impact POST and DELETE fail closed
        for hdrs in ({}, arbitrary_headers, iot_headers):
            r_log = client.post(
                "/api/impact/log",
                json={"profile_id": "user_a", "action_id": "metro_transit_swap"},
                headers=hdrs,
            )
            assert r_log.status_code == 401
            r_del = client.delete("/api/impact/user_a", headers=hdrs)
            assert r_del.status_code == 401

        # 3. Community POST fails closed
        for hdrs in ({}, arbitrary_headers, iot_headers):
            r_comm = client.post(
                "/api/community",
                json={"city_id": "mumbai", "neighborhood": "Andheri", "observation_type": "traffic_idling"},
                headers=hdrs,
            )
            assert r_comm.status_code == 401


# ---------------------------------------------------------------------------
# 2. Server-Side Identity, Ownership Enforcement & IDOR Prevention
# ---------------------------------------------------------------------------

def test_profile_update_allows_owner_and_blocks_cross_user_idor(tmp_path):
    with _isolated_sqlite_db(tmp_path):
        user_a = main_mod.AuthenticatedUser(user_id="user_a", display_name="User A")
        user_b = main_mod.AuthenticatedUser(user_id="user_b", display_name="User B")
        main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_a
        try:
            client = TestClient(main_mod.app)

            # Authenticated User A can update their own profile
            r_ok = client.put("/api/profile/user_a", json=_profile_payload("user_a", city_id="pune", size=3))
            assert r_ok.status_code == 200
            assert r_ok.json()["profile_id"] == "user_a"
            assert r_ok.json()["city_id"] == "pune"

            # User A cannot update User B's profile via path IDOR
            r_idor_path = client.put("/api/profile/user_b", json=_profile_payload("user_b", size=9))
            assert r_idor_path.status_code == 403

            # User A cannot spoof User B via body profile_id mismatch
            r_idor_body = client.put("/api/profile/user_a", json=_profile_payload("user_b", size=9))
            assert r_idor_body.status_code == 403

            # Verify User B's profile was not written
            assert db_mod.load_profile("user_b") is None

            # Switch authenticated principal to User B -> owns user_b
            main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_b
            r_b_ok = client.put("/api/profile/user_b", json=_profile_payload("user_b", city_id="delhi", size=2))
            assert r_b_ok.status_code == 200
            assert db_mod.load_profile("user_a").city_id == "pune"
        finally:
            main_mod.app.dependency_overrides.pop(main_mod._require_authenticated_user, None)


def test_impact_log_and_delete_prevent_idor_and_associate_authenticated_user(tmp_path):
    with _isolated_sqlite_db(tmp_path):
        user_a = main_mod.AuthenticatedUser(user_id="user_a")
        user_b = main_mod.AuthenticatedUser(user_id="user_b")
        client = TestClient(main_mod.app)

        async def _fake_city_aq(*_args, **_kwargs):
            from app.schemas import AirQualityOverview, DataSourceTier, FreshnessStatus, PollutantSet, StationMetadata, WeatherSnapshot
            return AirQualityOverview(
                city_id="mumbai",
                city_name="Mumbai",
                state="Maharashtra",
                source_tier=DataSourceTier.CAMS_MODEL,
                freshness=FreshnessStatus.FORECAST,
                is_ground_measured=False,
                station=StationMetadata(station_name="Test", provider="Test"),
                pollutants=PollutantSet(pm25=60.0),
                naqi=100,
                naqi_category="Satisfactory",
                naqi_validity_note="Test",
                weather=WeatherSnapshot(),
                ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
            )

        with patch("app.main.get_city_air_quality", side_effect=_fake_city_aq):
            # User B creates an impact record (without passing profile_id -> server assigns user_b)
            main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_b
            try:
                r_b_log = client.post(
                    "/api/impact/log",
                    json={"action_id": "metro_transit_swap", "trips_or_occurrences": 2, "distance_km": 10.0},
                )
                assert r_b_log.status_code == 200
                assert len(db_mod.list_action_logs("user_b")) == 1

                # Switch to User A
                main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_a

                # User A cannot assign a new impact record to User B
                r_a_spoof = client.post(
                    "/api/impact/log",
                    json={"profile_id": "user_b", "action_id": "metro_transit_swap"},
                )
                assert r_a_spoof.status_code == 403
                assert len(db_mod.list_action_logs("user_b")) == 1

                # User A logs their own record cleanly
                r_a_ok = client.post("/api/impact/log", json={"action_id": "metro_transit_swap"})
                assert r_a_ok.status_code == 200
                assert len(db_mod.list_action_logs("user_a")) == 1

                # User A cannot delete User B's impact record
                r_del_b = client.delete("/api/impact/user_b")
                assert r_del_b.status_code == 403
                assert len(db_mod.list_action_logs("user_b")) == 1

                # User A can delete only User A's records
                r_del_a = client.delete("/api/impact/user_a")
                assert r_del_a.status_code == 200
                assert len(db_mod.list_action_logs("user_a")) == 0
                assert len(db_mod.list_action_logs("user_b")) == 1
            finally:
                main_mod.app.dependency_overrides.pop(main_mod._require_authenticated_user, None)


def test_community_post_derives_server_author_and_rejects_impersonation(tmp_path):
    with _isolated_sqlite_db(tmp_path):
        user_a = main_mod.AuthenticatedUser(user_id="user_a", display_name="User A")
        main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_a
        try:
            client = TestClient(main_mod.app)

            # Valid post derives author_user_id from server identity without leaking author_user_id publicly
            r_ok = client.post(
                "/api/community",
                json={
                    "city_id": "mumbai",
                    "neighborhood": "Dadar West",
                    "observation_type": "traffic_idling",
                    "severity": "high",
                    "note": "Heavy school-bus queue",
                },
            )
            assert r_ok.status_code == 200
            body = r_ok.json()
            assert body["author_verified"] is True
            assert "author_user_id" not in body

            # Confirm DB stored server-derived author_user_id
            with db_mod._session() as db:
                row = db.query(db_mod.CommunityReportRow).first()
                assert row.author_user_id == "user_a"

            # Unexpected/impersonation fields must be rejected with 422
            for bad_field in (
                {"author_id": "admin"},
                {"user_id": "victim"},
                {"username": "other_user"},
                {"source_badge": "Official CPCB"},
            ):
                payload = {
                    "city_id": "mumbai",
                    "neighborhood": "Dadar West",
                    "observation_type": "traffic_idling",
                    **bad_field,
                }
                r_bad = client.post("/api/community", json=payload)
                assert r_bad.status_code == 422
        finally:
            main_mod.app.dependency_overrides.pop(main_mod._require_authenticated_user, None)


def test_unexpected_and_invalid_fields_rejected_across_mutations(tmp_path):
    with _isolated_sqlite_db(tmp_path):
        user_a = main_mod.AuthenticatedUser(user_id="user_a")
        main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_a
        try:
            client = TestClient(main_mod.app)

            # Extra field in profile rejected
            bad_prof = _profile_payload("user_a")
            bad_prof["is_admin"] = True
            assert client.put("/api/profile/user_a", json=bad_prof).status_code == 422

            # Invalid bounds in profile rejected
            bad_size = _profile_payload("user_a")
            bad_size["household_size"] = 0
            assert client.put("/api/profile/user_a", json=bad_size).status_code == 422

            # Extra / invalid fields in impact log rejected
            assert (
                client.post(
                    "/api/impact/log",
                    json={"action_id": "metro_transit_swap", "unexpected": 1},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    "/api/impact/log",
                    json={"action_id": "", "trips_or_occurrences": 0},
                ).status_code
                == 422
            )

            # Invalid observation_type or short neighborhood in community rejected
            assert (
                client.post(
                    "/api/community",
                    json={"city_id": "mumbai", "neighborhood": " ", "observation_type": "traffic_idling"},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    "/api/community",
                    json={"city_id": "mumbai", "neighborhood": "Bandra", "observation_type": "invalid_type"},
                ).status_code
                == 422
            )
        finally:
            main_mod.app.dependency_overrides.pop(main_mod._require_authenticated_user, None)


def test_public_reads_and_iot_device_auth_remain_compatible(tmp_path, monkeypatch):
    with _isolated_sqlite_db(tmp_path):
        client = TestClient(main_mod.app)

        # Public read endpoints still succeed without user auth
        assert client.get("/api/cities").status_code == 200
        assert client.get("/api/ml/metrics").status_code == 200
        assert client.get("/api/community/mumbai").status_code == 200
        # WP7 protected personal reads must fail closed without authentication
        assert client.get("/api/profile/default_mumbai_family").status_code == 401
        assert client.get("/api/impact/default_mumbai_family").status_code == 401

        # IoT device auth still works independently with configured IOT_DEVICE_TOKEN
        monkeypatch.setattr(main_mod.settings, "enable_iot_ingestion", True)
        monkeypatch.setattr(main_mod.settings, "iot_device_token", "iot-hardware-token-123")
        r_iot = client.post(
            "/api/iot/indoor",
            json={"profile_id": "default_mumbai_family", "pm25": 35.0},
            headers={"X-Device-Token": "iot-hardware-token-123"},
        )
        assert r_iot.status_code == 200
