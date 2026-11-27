"""Unit and integration tests for CPCB NAQI, validation, indoor advisor, exposure, impact, and RAG."""

from datetime import datetime, timedelta

from app.data_providers.validator import IST, classify_freshness, validate_pollutants
from app.engines.exposure import compute_slot_exposure
from app.engines.impact import compute_impact_summary
from app.engines.indoor_advisor import assess_indoor_air
from app.engines.naqi import compute_cpcb_naqi, compute_sub_index, naqi_category
from app.engines.route_scorer import evaluate_routes
from app.rag.retriever import get_retriever
from app.schemas import ActionLogInput, FreshnessStatus, HouseholdProfile, RouteOptionRequest


def test_cpcb_naqi_breakpoints_and_minimum_rule():
    assert compute_sub_index("pm25", 30.0) == 50
    assert compute_sub_index("pm25", 120.0) == 300
    assert naqi_category(285) == "Poor"

    # Insufficient pollutants (< 3) must return Unavailable
    aqi_insufficient, cat, _, _, _ = compute_cpcb_naqi({"pm25": 115.0, "pm10": 180.0})
    assert aqi_insufficient is None
    assert cat == "Unavailable"

    # Valid (>= 3 pollutants including PM2.5)
    aqi_valid, cat_valid, prom, _, _ = compute_cpcb_naqi({"pm25": 115.0, "pm10": 180.0, "no2": 60.0})
    assert aqi_valid is not None
    assert 200 <= aqi_valid <= 300
    assert cat_valid == "Poor"
    assert prom == "PM25"


def test_validator_never_zero_imputes_missing_or_invalid():
    cleaned, flags = validate_pollutants({"pm25": None, "pm10": -10.0, "no2": 45.2})
    assert cleaned.pm25 is None
    assert cleaned.pm10 is None
    assert cleaned.no2 == 45.2
    assert len(flags) >= 1


def test_freshness_classification():
    now = datetime.now(IST)
    assert classify_freshness(now - timedelta(minutes=20), now)[0] == FreshnessStatus.LIVE
    assert classify_freshness(now - timedelta(hours=3), now)[0] == FreshnessStatus.DELAYED
    assert classify_freshness(now - timedelta(hours=10), now)[0] == FreshnessStatus.UNAVAILABLE


def test_indoor_advisor_accounts_for_cooking_and_high_outdoor_pm25():
    profile = HouseholdProfile(
        city_id="mumbai",
        cooking_fuel="lpg",
        has_kitchen_exhaust=False,
        burns_incense_or_coils=True,
        has_air_purifier=False,
    )
    assessment = assess_indoor_air(outdoor_pm25=140.0, hourly_forecast=[], profile=profile)
    assert assessment.is_sensor_measured is False
    assert assessment.estimated_indoor_pm25 > 80.0
    assert "closed" in assessment.window_guidance.lower()
    assert any("exhaust" in r["title"].lower() or "kitchen" in r["title"].lower() for r in assessment.recommendations)


def test_exposure_and_impact_blank_until_logged():
    empty_impact = compute_impact_summary([])
    assert empty_impact.has_sufficient_data is False
    assert empty_impact.co2e_avoided_kg is None

    logged = compute_impact_summary(
        [ActionLogInput(action_id="metro_transit_swap", trips_or_occurrences=4, distance_km=10.0, replaced_mode="petrol_car", chosen_mode="metro")],
        baseline_exposure=1000.0,
        adjusted_exposure=820.0,
    )
    assert logged.has_sufficient_data is True
    assert logged.co2e_avoided_kg > 0
    assert logged.exposure_change_pct == 18.0
    assert compute_slot_exposure(100.0, 1.0, "vigorous", "none") > compute_slot_exposure(100.0, 1.0, "vigorous", "n95")


def test_route_scorer_orders_lower_exposure_first_when_requested():
    from app.schemas import ProvidedRouteInput, RoutePollutionSampleInput

    req = RouteOptionRequest(
        distance_km=10.0,
        mode="lower_exposure",
        candidate_routes=[
            ProvidedRouteInput(
                route_name="Arterial Highway",
                transport_mode="petrol_car",
                distance_km=10.0,
                duration_minutes=30.0,
                geometry_coordinates=[(19.07, 72.87), (19.12, 72.90)],
                geometry_source="openrouteservice",
                pollution_samples=[
                    RoutePollutionSampleInput(pm25=160.0, duration_minutes=15.0, source="corridor_sensor", observation_type="measured"),
                    RoutePollutionSampleInput(pm25=140.0, duration_minutes=15.0, source="corridor_sensor", observation_type="measured"),
                ],
            ),
            ProvidedRouteInput(
                route_name="Metro Rail Corridor",
                transport_mode="metro",
                distance_km=10.5,
                duration_minutes=35.0,
                geometry_coordinates=[(19.07, 72.87), (19.10, 72.88), (19.12, 72.90)],
                geometry_source="openrouteservice",
                pollution_samples=[
                    RoutePollutionSampleInput(pm25=70.0, duration_minutes=35.0, source="corridor_sensor", observation_type="measured"),
                ],
            ),
        ],
    )
    routes = evaluate_routes(req)
    assert len(routes) == 2
    assert routes[0].route_name == "Metro Rail Corridor"
    assert routes[0].relative_exposure_score < routes[-1].relative_exposure_score


def test_rag_retriever_returns_relevant_sources():
    docs = get_retriever().search("Should I open my windows while cooking LPG with high outdoor smog?", top_k=3)
    assert len(docs) == 3
    assert any("indoor" in d["topic"] for d in docs)


def test_cache_fallback_and_roundtrip():
    import asyncio
    from app.cache import cache_get, cache_set, cache_status

    async def _run():
        await cache_set("test:key", '{"ok": true}', ttl_seconds=60)
        val = await cache_get("test:key")
        status = await cache_status()
        return val, status

    val, status = asyncio.run(_run())
    assert val == '{"ok": true}'
    assert status in ("l1_memory+l2_redis", "l1_memory_ttl")


def test_fastapi_endpoints_and_timing_header():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    res = client.get("/api/cities")
    assert res.status_code == 200
    assert "X-Process-Time-Ms" in res.headers
    assert len(res.json()) == 7

    ml_res = client.get("/api/ml/metrics")
    assert ml_res.status_code == 200
    ml_json = ml_res.json()
    assert ml_json["outdoor_forecaster"] is not None
    assert ml_json["indoor_estimator"] is not None
    assert ml_json["indoor_estimator"]["synthetic_metrics_removed"] is True
    assert "test_r2" not in ml_json["indoor_estimator"]
    assert "test_mae" not in ml_json["indoor_estimator"]
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert "X-RateLimit-Limit" in res.headers


def test_rate_limiter_and_circuit_breaker():
    import asyncio
    from app.circuit_breaker import CircuitBreakerRegistry
    from app.rate_limit import check_rate_limit

    cb = CircuitBreakerRegistry(failure_threshold=2, cooldown_seconds=60)
    assert cb.allow("openaq") is True
    cb.record_failure("openaq")
    assert cb.allow("openaq") is True
    cb.record_failure("openaq")
    assert cb.allow("openaq") is False
    cb.record_success("openaq")
    assert cb.allow("openaq") is True

    async def _rl_test():
        ok1, rem1, _ = await check_rate_limit("203.0.113.9", "unit_test_bucket", limit=2, window_seconds=60)
        ok2, rem2, _ = await check_rate_limit("203.0.113.9", "unit_test_bucket", limit=2, window_seconds=60)
        ok3, rem3, retry = await check_rate_limit("203.0.113.9", "unit_test_bucket", limit=2, window_seconds=60)
        return (ok1, rem1), (ok2, rem2), (ok3, rem3, retry)

    r1, r2, r3 = asyncio.run(_rl_test())
    assert r1[0] is True and r1[1] == 1
    assert r2[0] is True and r2[1] == 0
    assert r3[0] is False and r3[1] == 0 and r3[2] >= 1


def test_openaq_unit_conversion_and_stale_sensor_filtering():
    import asyncio
    from unittest.mock import patch
    from datetime import timezone
    from app.data_providers.openaq_client import _convert_units, fetch_openaq_nearby_stations

    assert round(_convert_units("no2", 10.0, "ppb"), 2) == 18.8
    assert round(_convert_units("so2", 10.0, "ppb"), 2) == 26.2
    assert round(_convert_units("o3", 10.0, "ppb"), 2) == 19.6
    assert round(_convert_units("co", 1000.0, "ppb"), 3) == 1.145
    assert round(_convert_units("co", 640.0, "µg/m³"), 3) == 0.640

    now_utc = datetime.now(timezone.utc)
    fresh_iso = (now_utc - timedelta(minutes=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stale_iso = (now_utc - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class FakeClient:
        async def get(self, url, headers=None, params=None, timeout=None):
            if url.endswith("/v3/locations"):
                return FakeResp(200, {
                    "results": [{
                        "id": 7752,
                        "name": "Khadakpada, Kalyan - MPCB",
                        "coordinates": {"latitude": 19.25, "longitude": 73.13},
                        "provider": {"name": "CPCB"},
                        "sensors": [
                            {"id": 1, "parameter": {"name": "pm25", "units": "µg/m³"}},
                            {"id": 2, "parameter": {"name": "pm10", "units": "µg/m³"}},
                            {"id": 3, "parameter": {"name": "co", "units": "mg/m³"}},
                        ],
                    }]
                })
            if url.endswith("/latest"):
                return FakeResp(200, {
                    "results": [
                        {"sensorsId": 1, "value": 55.0, "datetime": {"utc": fresh_iso}},
                        {"sensorsId": 2, "value": 110.0, "datetime": {"utc": fresh_iso}},
                        # Stale CO (> 6h old) must be dropped!
                        {"sensorsId": 3, "value": 9.99, "datetime": {"utc": stale_iso}},
                    ]
                })
            # /hours returns empty -> skips 24h override cleanly
            return FakeResp(200, {"results": []})

    async def _run():
        with patch("app.data_providers.openaq_client.get_http_client", return_value=FakeClient()):
            return await fetch_openaq_nearby_stations(19.41, 73.27, "dummy-key")

    stations = asyncio.run(_run())
    assert len(stations) == 1
    _, pollutants, _, freshness, _, _ = stations[0]
    assert freshness == FreshnessStatus.LIVE
    assert pollutants.pm25 == 55.0
    assert pollutants.pm10 == 110.0
    assert pollutants.co is None


def test_location_hierarchy_endpoint():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    res = client.get("/api/locations/hierarchy")
    assert res.status_code == 200
    tree = res.json()
    assert "India" in tree
    assert "Maharashtra" in tree["India"]
    assert "Thane" in tree["India"]["Maharashtra"]
    assert "Shahapur" in tree["India"]["Maharashtra"]["Thane"]
    vasind_entries = tree["India"]["Maharashtra"]["Thane"]["Shahapur"]
    assert any(a["pincode"] == "421601" and a["area"] == "Vasind" for a in vasind_entries)


def test_who_24h_ratio_and_cpcb_pm10_prominence():
    # Issue 1 & 2 verification: PM2.5 49.26 + PM10 140.4 + NO2 55.46 -> CPCB NAQI driven by PM10 (~127)
    aqi, cat, prom, subs, _ = compute_cpcb_naqi({"pm25": 49.26, "pm10": 140.4, "no2": 55.46})
    assert prom == "PM10"
    assert aqi == subs["pm10"]
    assert 125 <= aqi <= 130
    assert cat == "Moderate"
    # WHO 2021 24-hour PM2.5 guideline is 15 ug/m3 (not 5 ug/m3 annual)
    assert round(49.26 / 15.0, 1) == 3.3


def test_physics_indoor_mass_balance_estimator_and_feature_parity():
    import pandas as pd
    from app.engines.indoor_advisor import solve_mass_balance_scenario
    from app.ml.features import FEATURE_COLUMNS, build_forecast_features

    no_purifier = HouseholdProfile(
        city_id="mumbai",
        cooking_fuel="lpg",
        has_kitchen_exhaust=False,
        burns_incense_or_coils=True,
        has_air_purifier=False,
    )
    with_purifier = HouseholdProfile(
        city_id="mumbai",
        cooking_fuel="lpg",
        has_kitchen_exhaust=False,
        burns_incense_or_coils=True,
        has_air_purifier=True,
        purifier_cadr_m3h=300.0,
    )

    res_no = solve_mass_balance_scenario(120.0, no_purifier)
    res_yes = solve_mass_balance_scenario(120.0, with_purifier)
    assert res_no["filtration_benefit_ug_m3"] == 0.0
    assert res_yes["filtration_benefit_ug_m3"] > 10.0
    assert res_yes["predicted_indoor_pm25_ug_m3"] < res_no["predicted_indoor_pm25_ug_m3"]
    assert res_no["uncertainty_range_ug_m3"][0] < res_no["predicted_indoor_pm25_ug_m3"] < res_no["uncertainty_range_ug_m3"][1]
    assert "ug/m3" in res_no["units"]
    assert "dC_in/dt" in res_no["equation"]
    assert "rated purifier CADR" in res_no["assumptions"]

    def _assert_unrounded_conservation(res):
        u = res["unrounded_conservation_ug_m3"]
        total_sum = (
            u["initial_indoor_contribution"]
            + u["outdoor_infiltration_contribution"]
            + u["indoor_source_contribution"]
        )
        assert abs(total_sum - u["predicted_indoor_pm25"]) < 1e-9

    _assert_unrounded_conservation(res_no)
    _assert_unrounded_conservation(res_yes)

    # 1. Zero indoor source strength (S = 0)
    z_src = solve_mass_balance_scenario(100.0, no_purifier, emission_rate_ug_h=0.0, initial_indoor_pm25=50.0)
    _assert_unrounded_conservation(z_src)
    assert z_src["unrounded_conservation_ug_m3"]["indoor_source_contribution"] == 0.0

    # 2. Zero outdoor concentration (C_out = 0)
    z_out = solve_mass_balance_scenario(0.0, no_purifier, initial_indoor_pm25=40.0)
    _assert_unrounded_conservation(z_out)
    assert z_out["unrounded_conservation_ug_m3"]["outdoor_infiltration_contribution"] == 0.0

    # 3. Zero air exchange rate (lambda = 0)
    z_ach = solve_mass_balance_scenario(120.0, no_purifier, air_exchange_rate_h=0.0, initial_indoor_pm25=30.0)
    _assert_unrounded_conservation(z_ach)
    assert z_ach["unrounded_conservation_ug_m3"]["outdoor_infiltration_contribution"] == 0.0

    # 4. Zero purifier CADR -> k_filter = CADR / V = 0 (and verify rated CADR avoids double efficiency multiplication)
    z_cadr = solve_mass_balance_scenario(120.0, with_purifier, purifier_cadr_m3h=0.0)
    _assert_unrounded_conservation(z_cadr)
    assert z_cadr["parameters"]["filtration_rate_k_filter_h"]["value"] == 0.0
    assert z_cadr["unrounded_conservation_ug_m3"]["filtration_benefit"] == 0.0
    cadr_check = solve_mass_balance_scenario(120.0, with_purifier, purifier_cadr_m3h=240.0, room_volume_m3=120.0)
    assert cadr_check["parameters"]["filtration_rate_k_filter_h"]["value"] == 2.0

    # 5. Very high filtration rate (CADR = 2400 m3/h -> k_filter = 20 h^-1)
    hi_filt = solve_mass_balance_scenario(150.0, with_purifier, purifier_cadr_m3h=2400.0, room_volume_m3=120.0, duration_hours=1.0)
    _assert_unrounded_conservation(hi_filt)
    assert hi_filt["unrounded_conservation_ug_m3"]["predicted_indoor_pm25"] < 20.0

    # 6. Zero-duration (t = 0) and steady-state convergence as duration increases (t = 48h -> C_ss)
    t_zero = solve_mass_balance_scenario(100.0, no_purifier, duration_hours=0.0, initial_indoor_pm25=55.0)
    _assert_unrounded_conservation(t_zero)
    assert abs(t_zero["unrounded_conservation_ug_m3"]["predicted_indoor_pm25"] - 55.0) < 1e-12
    assert t_zero["unrounded_conservation_ug_m3"]["outdoor_infiltration_contribution"] == 0.0
    assert t_zero["unrounded_conservation_ug_m3"]["indoor_source_contribution"] == 0.0

    t_long = solve_mass_balance_scenario(120.0, no_purifier, duration_hours=48.0, initial_indoor_pm25=25.0)
    _assert_unrounded_conservation(t_long)
    u_long = t_long["unrounded_conservation_ug_m3"]
    assert abs(u_long["predicted_indoor_pm25"] - u_long["steady_state_pm25"]) < 1e-6

    # 7. Measured current sensor observation vs 1h modeled prediction must stay strictly separated
    profile = no_purifier
    from app.engines.indoor_advisor import assess_indoor_air
    assessed_sensor = assess_indoor_air(outdoor_pm25=140.0, hourly_forecast=[], profile=profile, measured_indoor_pm25=18.0)
    pb_sensor = assessed_sensor.physics_breakdown
    assert assessed_sensor.is_sensor_measured is True
    assert assessed_sensor.measured_indoor_pm25_ug_m3 == 18.0
    assert pb_sensor["measured_indoor_pm25_ug_m3"] == 18.0
    assert pb_sensor["predicted_indoor_pm25_ug_m3"] != 18.0
    assert assessed_sensor.predicted_indoor_pm25_ug_m3 == pb_sensor["predicted_indoor_pm25_ug_m3"]
    assert assessed_sensor.estimated_indoor_pm25 == 18.0
    assessed_unmeasured = assess_indoor_air(outdoor_pm25=140.0, hourly_forecast=[], profile=profile, measured_indoor_pm25=None)
    assert assessed_unmeasured.measured_indoor_pm25_ug_m3 is None
    assert assessed_unmeasured.estimated_indoor_pm25 == assessed_unmeasured.predicted_indoor_pm25_ug_m3
    assert pb_sensor["sensor_uncertainty_range_ug_m3"] is None
    assert "unavailable" in pb_sensor["sensor_uncertainty_note"].lower()
    assert "+/-30%" in pb_sensor["confidence_indicator"]
    assert "outdoor-background equilibrium" in pb_sensor["assumptions"].lower()
    _assert_unrounded_conservation(pb_sensor)

    # 8. Positive loss below 1e-12 (L = 1e-13) uses -expm1 (NOT zero-loss limit) vs high-precision Decimal reference
    from decimal import Decimal, getcontext
    getcontext().prec = 50
    sub_1e12 = solve_mass_balance_scenario(
        outdoor_pm25=100.0,
        profile=no_purifier,
        duration_hours=100.0,
        air_exchange_rate_h=1e-13,
        penetration_factor=0.8,
        emission_rate_ug_h=1200.0,  # S/V = 10 ug/(m3*h)
        room_volume_m3=120.0,
        deposition_rate_h=0.0,
        purifier_cadr_m3h=0.0,
        initial_indoor_pm25=20.0,
    )
    _assert_unrounded_conservation(sub_1e12)
    L_d = Decimal("1e-13")
    t_d = Decimal("100")
    sv_d = Decimal("10")
    infil_d = Decimal("0.8") * L_d * Decimal("100")
    exact_ref = float(
        Decimal("20") * (-L_d * t_d).exp()
        + ((infil_d + sv_d) / L_d) * (Decimal("1") - (-L_d * t_d).exp())
    )
    assert abs(sub_1e12["unrounded_conservation_ug_m3"]["predicted_indoor_pm25"] - exact_ref) < 1e-11
    # Confirm exact zero-loss (L = 0) works cleanly too
    exact_zero_loss = solve_mass_balance_scenario(
        outdoor_pm25=100.0,
        profile=no_purifier,
        duration_hours=1.0,
        air_exchange_rate_h=0.0,
        deposition_rate_h=0.0,
        purifier_cadr_m3h=0.0,
        emission_rate_ug_h=1200.0,
        room_volume_m3=120.0,
        initial_indoor_pm25=20.0,
    )
    assert exact_zero_loss["unrounded_conservation_ug_m3"]["predicted_indoor_pm25"] == 30.0

    # 8b. Very small positive loss rate (L = 1e-8) exercises -expm1 numerical stability
    tiny_loss = solve_mass_balance_scenario(
        outdoor_pm25=100.0,
        profile=no_purifier,
        duration_hours=1.0,
        air_exchange_rate_h=1e-8,
        penetration_factor=0.8,
        emission_rate_ug_h=1200.0,  # S/V = 10 ug/(m3*h)
        room_volume_m3=120.0,
        deposition_rate_h=0.0,
        purifier_cadr_m3h=0.0,
        initial_indoor_pm25=20.0,
    )
    _assert_unrounded_conservation(tiny_loss)
    u_tiny = tiny_loss["unrounded_conservation_ug_m3"]
    # Over 1h with tiny loss L=1e-8, indoor source adds ~10.0 ug/m3 accurately without exp cancellation
    assert abs(u_tiny["indoor_source_contribution"] - 10.0) < 1e-6

    # 9. Negative duration, non-finite inputs, and invalid sensor_tolerance_pct rejected cleanly via ValueError
    import pytest
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, duration_hours=-0.5)
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(float("nan"), no_purifier)
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(float("inf"), no_purifier)
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, measured_indoor_pm25=float("nan"))
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, duration_hours=float("inf"))
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, air_exchange_rate_h=float("-inf"))
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(-5.0, no_purifier)
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, measured_indoor_pm25=25.0, sensor_tolerance_pct=-1.0)
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, measured_indoor_pm25=25.0, sensor_tolerance_pct=float("nan"))
    with pytest.raises(ValueError):
        solve_mass_balance_scenario(100.0, no_purifier, measured_indoor_pm25=25.0, sensor_tolerance_pct=float("inf"))
    # Zero PM2.5 reading is accepted cleanly
    zero_sensor = solve_mass_balance_scenario(100.0, no_purifier, measured_indoor_pm25=0.0)
    assert zero_sensor["measured_indoor_pm25_ug_m3"] == 0.0

    ts = pd.date_range("2026-11-24 00:00", periods=36, freq="h")
    df = pd.DataFrame({
        "timestamp": ts,
        "pm25": [40.0 + (i % 12) * 2.0 for i in range(36)],
        "temperature_2m": [25.0] * 36,
        "relative_humidity_2m": [60.0] * 36,
        "wind_speed_10m": [8.0] * 36,
        "surface_pressure": [1012.0] * 36,
        "precipitation": [0.0] * 36,
    })
    feat_df = build_forecast_features(df, include_targets=False)
    for col in FEATURE_COLUMNS:
        assert col in feat_df.columns
    assert feat_df.iloc[-1][FEATURE_COLUMNS].isna().sum() == 0
