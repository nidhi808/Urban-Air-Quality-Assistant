"""Tests for Milestone 2 Work Package 5: Routine Planner ODE Physics & Sustainable Action Logging."""

from __future__ import annotations

import math
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

import app.db.database as db_mod
import app.main as main_mod
from app.engines.impact import EMISSION_FACTORS_KG_PER_PKM, IDLING_EMISSION_KG_PER_MIN, compute_impact_summary
from app.engines.indoor_advisor import solve_mass_balance_scenario
from app.engines.routine_planner import default_mumbai_family, generate_clean_air_action_plan
from app.schemas import (
    ActionLogInput,
    AirQualityOverview,
    BudgetTier,
    DataSourceTier,
    FamilyMemberInput,
    FamilyRole,
    FreshnessStatus,
    HourlyForecastPoint,
    HouseholdProfile,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


@contextmanager
def _isolated_sqlite_db(tmp_path):
    db_file = tmp_path / "test_wp5_isolated.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db_mod.Base.metadata.create_all(bind=engine)

    with patch.object(db_mod, "_ENGINE", engine), patch.object(db_mod, "_SessionLocal", SessionLocal):
        try:
            yield db_mod, engine
        finally:
            engine.dispose()


def _make_aq(
    pm25: float | None = 140.0,
    is_ground_measured: bool = True,
    hourly: list[HourlyForecastPoint] | None = None,
) -> AirQualityOverview:
    return AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.GROUND_STATION if is_ground_measured else DataSourceTier.CAMS_MODEL,
        freshness=FreshnessStatus.LIVE if is_ground_measured else FreshnessStatus.FORECAST,
        is_ground_measured=is_ground_measured,
        station=StationMetadata(station_name="Bandra", provider="WAQI"),
        pollutants=PollutantSet(pm25=pm25),
        naqi=260 if pm25 and pm25 >= 100 else None,
        naqi_category="Poor" if pm25 and pm25 >= 100 else "Unavailable",
        naqi_validity_note="Test snapshot",
        weather=WeatherSnapshot(),
        hourly_forecast=hourly if hourly is not None else [],
        ml_forecast={"model_name": "v2.0.0 XGBoost"},
    )


# ---------------------------------------------------------------------------
# 1. Routine Planner Physics & Provenance
# ---------------------------------------------------------------------------

def test_routine_planner_reuses_ode_instead_of_hardcoded_080_factor():
    profile = HouseholdProfile(
        profile_id="high_src",
        city_id="mumbai",
        cooking_fuel="lpg",
        has_kitchen_exhaust=False,
        burns_incense_or_coils=True,
        has_air_purifier=False,
        window_type="openable",
        members=[
            FamilyMemberInput(
                name="WFH Adult",
                role=FamilyRole.WFH_ADULT,
                commute_mode="none",
                commute_minutes_one_way=0,
                preferred_outdoor_hour=8,
                outdoor_duration_minutes=60,
                outdoor_intensity="light",
                mask_type="none",
            )
        ],
    )
    aq = _make_aq(
        pm25=140.0,
        hourly=[
            HourlyForecastPoint(timestamp_ist="2026-11-28T08:00:00+05:30", hour_label="08:00", pm25=140.0),
            HourlyForecastPoint(timestamp_ist="2026-11-28T14:00:00+05:30", hour_label="14:00", pm25=80.0),
        ],
    )
    plan = generate_clean_air_action_plan(aq, profile)
    indoor_slot = [s for s in plan.member_plans[0].schedule_slots if s.environment == "Indoor (managed)"][0]

    # Indoor dwell hours = 16.0 - 1.0 - 0.0 = 15.0 h
    base_ode = solve_mass_balance_scenario(outdoor_pm25=140.0, profile=profile, duration_hours=15.0)
    ctrl_profile = profile.model_copy(update={"burns_incense_or_coils": False, "has_kitchen_exhaust": True, "window_type": "limited"})
    ctrl_ode = solve_mass_balance_scenario(outdoor_pm25=140.0, profile=ctrl_profile, duration_hours=15.0)

    # Must match the exact mass-balance ODE result, NOT base * 0.80
    assert indoor_slot.pm25_used == ctrl_ode["predicted_indoor_pm25_ug_m3"]
    assert indoor_slot.pm25_used != round(max(6.0, float(base_ode["predicted_indoor_pm25_ug_m3"]) * 0.80), 1)
    assert indoor_slot.pm25_source == "modelled_indoor_ode"


def test_optimal_household_does_not_receive_fake_20pct_indoor_reduction():
    clean_profile = HouseholdProfile(
        profile_id="already_clean",
        city_id="mumbai",
        cooking_fuel="electric_induction",
        has_kitchen_exhaust=True,
        burns_incense_or_coils=False,
        has_air_purifier=True,
        purifier_cadr_m3h=250.0,
        window_type="sealed_ac",
        members=[
            FamilyMemberInput(
                name="WFH Adult",
                role=FamilyRole.WFH_ADULT,
                commute_mode="none",
                commute_minutes_one_way=0,
                preferred_outdoor_hour=14,
                outdoor_duration_minutes=60,
                outdoor_intensity="light",
                mask_type="none",
            )
        ],
    )
    aq = _make_aq(
        pm25=70.0,
        hourly=[HourlyForecastPoint(timestamp_ist="2026-11-28T14:00:00+05:30", hour_label="14:00", pm25=70.0)],
    )
    plan = generate_clean_air_action_plan(aq, clean_profile)
    m = plan.member_plans[0]
    expected_ode = solve_mass_balance_scenario(outdoor_pm25=70.0, profile=clean_profile, duration_hours=15.0)
    indoor_slot = [s for s in m.schedule_slots if s.environment == "Indoor (managed)"][0]

    assert indoor_slot.pm25_used == expected_ode["predicted_indoor_pm25_ug_m3"]
    assert m.baseline_exposure == m.adjusted_exposure


def test_routine_distinguishes_measured_indoor_sensor_vs_modelled_ode():
    profile = default_mumbai_family()
    aq = _make_aq(
        pm25=110.0,
        is_ground_measured=False,
        hourly=[HourlyForecastPoint(timestamp_ist="2026-11-28T14:00:00+05:30", hour_label="14:00", pm25=85.0)],
    )

    plan_measured = generate_clean_air_action_plan(aq, profile, measured_indoor_pm25=48.0)
    assert plan_measured.indoor_assessment.is_sensor_measured is True
    assert "live IoT indoor sensor" in (plan_measured.routine_methodology_note or "")

    plan_modelled = generate_clean_air_action_plan(aq, profile, measured_indoor_pm25=None)
    assert plan_modelled.indoor_assessment.is_sensor_measured is False
    assert "no indoor sensor connected" in (plan_modelled.routine_methodology_note or "")


def test_routine_handles_missing_outdoor_inputs_explicitly_without_fake_75_or_65():
    profile = default_mumbai_family()
    aq_missing = _make_aq(pm25=None, is_ground_measured=False, hourly=[])

    plan_no_sensor = generate_clean_air_action_plan(aq_missing, profile, measured_indoor_pm25=None)
    for m in plan_no_sensor.member_plans:
        assert m.baseline_exposure is None
        assert m.adjusted_exposure is None
        assert m.estimated_reduction_pct is None
        assert m.data_availability_note is not None
        for s in m.schedule_slots:
            assert s.pm25_used is None
            assert s.relative_exposure is None
            assert s.pm25_source == "unavailable"

    # With an indoor sensor even when outdoor is missing: outdoor stays unavailable, no totals fabricated
    plan_with_sensor = generate_clean_air_action_plan(aq_missing, profile, measured_indoor_pm25=41.5)
    assert plan_with_sensor.indoor_assessment.measured_indoor_pm25_ug_m3 == 41.5
    assert plan_with_sensor.member_plans[0].baseline_exposure is None


def test_routine_preserves_zero_outdoor_pm25_without_falsy_fallback():
    profile = default_mumbai_family()
    aq_zero = _make_aq(pm25=0.0, is_ground_measured=True, hourly=[])
    plan = generate_clean_air_action_plan(aq_zero, profile)
    outdoor_slot = plan.member_plans[0].schedule_slots[0]
    assert outdoor_slot.pm25_used == 0.0


# ---------------------------------------------------------------------------
# 2. Sustainable Action Logging & Impact Engine
# ---------------------------------------------------------------------------

def test_transport_action_uses_actual_user_inputs_and_bounds_non_negative():
    # 3 trips x 12.5 km petrol_car (0.171) -> bus (0.045) = 3 * 12.5 * 0.126 = 4.725 -> 4.72 or 4.73 kg
    summary = compute_impact_summary(
        [
            ActionLogInput(
                action_id="metro_transit_swap",
                trips_or_occurrences=3,
                distance_km=12.5,
                replaced_mode="petrol_car",
                chosen_mode="bus",
                duration_minutes=40.0,
            )
        ],
        baseline_exposure=500.0,
        adjusted_exposure=400.0,
    )
    expected = round(3 * 12.5 * (EMISSION_FACTORS_KG_PER_PKM["petrol_car"] - EMISSION_FACTORS_KG_PER_PKM["bus"]), 2)
    assert summary.co2e_avoided_kg == expected
    assert summary.high_pollution_hours_avoided == 2.0
    assert "bus" in summary.calculation_breakdowns[0]

    # True zero: 0 km trip or higher-emission chosen mode yields 0.0 (not None)
    zero_dist = compute_impact_summary(
        [ActionLogInput(action_id="walk_short_trip", trips_or_occurrences=2, distance_km=0.0, replaced_mode="petrol_car", chosen_mode="walk")]
    )
    assert zero_dist.co2e_avoided_kg == 0.0

    reverse_mode = compute_impact_summary(
        [ActionLogInput(action_id="metro_transit_swap", trips_or_occurrences=1, distance_km=10.0, replaced_mode="walk", chosen_mode="metro")]
    )
    assert reverse_mode.co2e_avoided_kg == 0.0


def test_no_vehicle_idling_uses_duration_and_vehicle_type():
    summary = compute_impact_summary(
        [ActionLogInput(action_id="no_vehicle_idling", trips_or_occurrences=5, duration_minutes=12.0, replaced_mode="diesel_car")]
    )
    expected = round(5 * 12.0 * IDLING_EMISSION_KG_PER_MIN["diesel_car"], 2)
    assert summary.co2e_avoided_kg == expected
    assert "diesel_car" in summary.calculation_breakdowns[0]


def test_certified_hepa_monitor_and_non_transport_actions_do_not_fabricate_co2e():
    logs = [
        ActionLogInput(action_id="certified_hepa_monitor", trips_or_occurrences=2, duration_minutes=90.0),
        ActionLogInput(action_id="n95_commute_mask", trips_or_occurrences=1, duration_minutes=60.0),
        ActionLogInput(action_id="induction_cooking_upgrade", trips_or_occurrences=1, duration_minutes=30.0),
    ]
    summary = compute_impact_summary(logs)
    assert summary.has_sufficient_data is True
    assert summary.actions_completed == 4
    # Transport CO2e savings MUST remain None (not 0.0, not 10 km car->metro)
    assert summary.co2e_avoided_kg is None
    assert summary.high_pollution_hours_avoided == 4.5
    joined = " ".join(summary.calculation_breakdowns)
    assert "petrol_car" not in joined
    assert "metro" not in joined
    assert "not applicable" in joined.lower() or "grid-mix dependent" in joined.lower()


def test_non_transport_without_duration_keeps_hours_none():
    summary = compute_impact_summary([ActionLogInput(action_id="certified_hepa_monitor", trips_or_occurrences=1)])
    assert summary.actions_completed == 1
    assert summary.co2e_avoided_kg is None
    assert summary.high_pollution_hours_avoided is None


def test_action_log_validation_rejects_bad_inputs():
    # Unsupported action_id
    with pytest.raises(ValidationError):
        ActionLogInput(action_id="unsupported_action")

    # Unsupported transport mode
    with pytest.raises(ValidationError):
        ActionLogInput(action_id="metro_transit_swap", distance_km=5.0, replaced_mode="rocket", chosen_mode="metro")

    # Negative, NaN, Inf distance_km
    for bad_dist in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            ActionLogInput(action_id="metro_transit_swap", distance_km=bad_dist, replaced_mode="petrol_car", chosen_mode="metro")

    # Negative or NaN duration_minutes
    for bad_dur in (-5.0, float("nan")):
        with pytest.raises(ValidationError):
            ActionLogInput(action_id="certified_hepa_monitor", duration_minutes=bad_dur)

    # Non-transport action rejecting transport params
    with pytest.raises(ValidationError):
        ActionLogInput(action_id="certified_hepa_monitor", distance_km=10.0, replaced_mode="petrol_car", chosen_mode="metro")

    # No-idling rejecting distance_km
    with pytest.raises(ValidationError):
        ActionLogInput(action_id="no_vehicle_idling", distance_km=10.0, duration_minutes=10.0, replaced_mode="petrol_car")


# ---------------------------------------------------------------------------
# 3. Database Migration, Legacy Compatibility & Authenticated API Integration
# ---------------------------------------------------------------------------

def test_legacy_sqlite_migration_and_pre_wp5_hepa_rows_handled_safely(tmp_path):
    db_file = tmp_path / "legacy_wp5.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        # Simulate pre-WP5 schema without duration_minutes + legacy bogus hardcoded values on HEPA row
        conn.execute(
            text(
                """
                CREATE TABLE action_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id VARCHAR(64) NOT NULL,
                    action_id VARCHAR(64) NOT NULL,
                    occurrences INTEGER DEFAULT 1,
                    distance_km FLOAT DEFAULT 10.0,
                    replaced_mode VARCHAR(32) DEFAULT 'petrol_car',
                    chosen_mode VARCHAR(32) DEFAULT 'metro',
                    created_at DATETIME
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO action_logs (profile_id, action_id, occurrences, distance_km, replaced_mode, chosen_mode)
                VALUES ('user_legacy', 'certified_hepa_monitor', 2, 10.0, 'petrol_car', 'metro')
                """
            )
        )
    engine.dispose()

    class _FakeSettings:
        database_url = f"sqlite:///{db_file.as_posix()}"

    orig_engine = db_mod._ENGINE
    orig_session = db_mod._SessionLocal
    try:
        db_mod._ENGINE = None
        db_mod._SessionLocal = None
        with patch("app.db.database.get_settings", return_value=_FakeSettings()):
            db_mod.init_db()
            cols = {c["name"] for c in inspect(db_mod._ENGINE).get_columns("action_logs")}
            assert "duration_minutes" in cols

            logs = db_mod.list_action_logs("user_legacy")
            assert len(logs) == 1
            assert logs[0].distance_km is None
            assert logs[0].replaced_mode is None
            assert logs[0].chosen_mode is None

            summary = compute_impact_summary(logs)
            assert summary.co2e_avoided_kg is None
    finally:
        if db_mod._ENGINE is not None:
            db_mod._ENGINE.dispose()
        db_mod._ENGINE = orig_engine
        db_mod._SessionLocal = orig_session


def test_api_impact_log_validation_auth_and_missing_outdoor_get_impact(tmp_path):
    with _isolated_sqlite_db(tmp_path):
        client = TestClient(main_mod.app)
        user_a = main_mod.AuthenticatedUser(user_id="user_a", display_name="User A")

        # Unauthenticated must stay 401 fail-closed
        r_unauth = client.post(
            "/api/impact/log",
            json={"action_id": "certified_hepa_monitor", "trips_or_occurrences": 1, "duration_minutes": 60},
        )
        assert r_unauth.status_code == 401

        main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_a
        try:
            # Invalid non-transport payload with transport fields -> 422
            r_bad = client.post(
                "/api/impact/log",
                json={"action_id": "certified_hepa_monitor", "distance_km": 10.0, "replaced_mode": "petrol_car", "chosen_mode": "metro"},
            )
            assert r_bad.status_code == 422

            # Unsupported action_id -> 422
            r_unknown = client.post("/api/impact/log", json={"action_id": "fake_action"})
            assert r_unknown.status_code == 422

            # Missing outdoor PM2.5 in get_city_air_quality must not raise TypeError in get_impact
            async def _fake_missing_aq(*_args, **_kwargs):
                return _make_aq(pm25=None, is_ground_measured=False, hourly=[])

            with patch("app.main.get_city_air_quality", side_effect=_fake_missing_aq):
                r_hepa = client.post(
                    "/api/impact/log",
                    json={"action_id": "certified_hepa_monitor", "trips_or_occurrences": 2, "duration_minutes": 45},
                )
                assert r_hepa.status_code == 200
                body = r_hepa.json()
                assert body["actions_completed"] == 2
                assert body["co2e_avoided_kg"] is None
                assert body["high_pollution_hours_avoided"] == 1.5
                assert body["exposure_change_pct"] is None

                # Verify real user-entered transport input persists & updates CO2e accurately
                r_bus = client.post(
                    "/api/impact/log",
                    json={
                        "action_id": "metro_transit_swap",
                        "trips_or_occurrences": 2,
                        "distance_km": 15.0,
                        "replaced_mode": "two_wheeler",
                        "chosen_mode": "train",
                    },
                )
                assert r_bus.status_code == 200
                body2 = r_bus.json()
                expected_co2 = round(2 * 15.0 * (0.062 - 0.025), 2)
                assert math.isclose(body2["co2e_avoided_kg"], expected_co2, abs_tol=1e-6)
        finally:
            main_mod.app.dependency_overrides.pop(main_mod._require_authenticated_user, None)
