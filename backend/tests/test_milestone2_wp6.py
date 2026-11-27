"""Regression tests for Milestone 2 Work Package 6: Route Scoring Transparency & Scientific Correctness."""

from __future__ import annotations

import math
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import app.main as main_mod
from app.engines.route_scorer import _haversine_km, evaluate_route_comparison, evaluate_routes
from app.schemas import (
    AirQualityOverview,
    DataSourceTier,
    FreshnessStatus,
    PollutantSet,
    ProvidedRouteInput,
    RouteOptionRequest,
    RoutePollutionSampleInput,
    StationMetadata,
    WeatherSnapshot,
)


def _make_aq(pm25: float | None = 100.0, is_ground: bool = True, ts: str | None = "2026-11-28T01:00:00+05:30") -> AirQualityOverview:
    return AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.GROUND_STATION if is_ground else DataSourceTier.CAMS_MODEL,
        freshness=FreshnessStatus.LIVE if is_ground else FreshnessStatus.FORECAST,
        is_ground_measured=is_ground,
        last_measured_ist=ts,
        station=StationMetadata(station_name="Bandra", provider="WAQI"),
        pollutants=PollutantSet(pm25=pm25),
        naqi=200 if pm25 and pm25 >= 90 else None,
        naqi_category="Moderate" if pm25 else "Unavailable",
        naqi_validity_note="Test",
        weather=WeatherSnapshot(),
        ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
    )


def _sample_provider_route(
    name: str,
    mode: str,
    distance_km: float,
    duration_min: float,
    coords: list[tuple[float, float]],
    samples: list[RoutePollutionSampleInput] | None,
) -> ProvidedRouteInput:
    return ProvidedRouteInput(
        route_name=name,
        transport_mode=mode,
        distance_km=distance_km,
        duration_minutes=duration_min,
        geometry_coordinates=coords,
        geometry_source="openrouteservice",
        pollution_samples=samples,
    )


# 1. No routing provider or route geometry available
def test_no_routing_provider_or_geometry_returns_unavailable_without_synthetic_routes():
    res = evaluate_route_comparison(RouteOptionRequest(city_id="mumbai", distance_km=10.0, mode="balanced"), aq=_make_aq(120.0))
    assert res.comparison_supported is False
    assert res.status == "unavailable"
    assert res.geometry_available is False
    assert res.recommended_route_name is None
    assert res.required_configuration is not None
    assert len(res.routes) == 1
    r = res.routes[0]
    assert r.geometry_available is False
    assert r.geometry_coordinates is None
    assert r.relative_exposure_score is None
    assert r.weighted_route_score is None
    assert r.duration_minutes is None
    assert r.estimated_co2e_kg is None
    assert r.is_recommended is False
    assert r.distance_source == "user_input_only"


# 2. Straight-line fallback correctly labelled and never represented as road route
def test_straight_line_fallback_labelled_straight_line_estimate_only():
    req = RouteOptionRequest(
        origin_lat=19.0760,
        origin_lon=72.8777,
        destination_lat=19.2183,
        destination_lon=72.9781,
        origin_label="Mumbai Center",
        destination_label="Thane",
    )
    res = evaluate_route_comparison(req, aq=_make_aq(95.0))
    expected_km = round(_haversine_km(19.0760, 72.8777, 19.2183, 72.9781), 2)
    assert res.comparison_supported is False
    assert res.distance_source == "straight_line_estimate"
    assert res.geometry_available is False
    assert res.routes[0].distance_km == expected_km
    assert res.routes[0].distance_source == "straight_line_estimate"
    assert res.routes[0].duration_minutes is None
    assert res.routes[0].relative_exposure_score is None
    assert res.routes[0].estimated_co2e_kg is None
    assert res.routes[0].is_recommended is False


# 3. Actual provider geometry preserved without synthetic modification
def test_actual_provider_geometry_preserved_verbatim():
    coords_a = [(19.0760, 72.8777), (19.0850, 72.8810), (19.0950, 72.8900)]
    coords_b = [(19.0760, 72.8777), (19.0710, 72.8890), (19.0950, 72.8900)]
    req = RouteOptionRequest(
        mode="balanced",
        candidate_routes=[
            _sample_provider_route(
                "Route 1",
                "petrol_car",
                8.0,
                24.0,
                coords_a,
                [RoutePollutionSampleInput(pm25=90.0, duration_minutes=24.0, source="corridor_station", observation_type="measured")],
            ),
            _sample_provider_route(
                "Route 2",
                "metro",
                9.0,
                30.0,
                coords_b,
                [RoutePollutionSampleInput(pm25=60.0, duration_minutes=30.0, source="corridor_station", observation_type="measured")],
            ),
        ],
    )
    res = evaluate_route_comparison(req)
    by_name = {r.route_name: r for r in res.routes}
    assert by_name["Route 1"].geometry_coordinates == coords_a
    assert by_name["Route 2"].geometry_coordinates == coords_b
    assert by_name["Route 1"].geometry_source == "openrouteservice"


# 4. Missing pollution data produces unavailable exposure
def test_route_with_geometry_but_missing_pollution_data_returns_unavailable_exposure():
    req = RouteOptionRequest(
        mode="balanced",
        candidate_routes=[
            _sample_provider_route("Real Road 1", "petrol_car", 10.0, 30.0, [(19.07, 72.87), (19.12, 72.90)], None),
            _sample_provider_route("Real Road 2", "bus", 11.0, 35.0, [(19.07, 72.87), (19.11, 72.92)], None),
        ],
    )
    res = evaluate_route_comparison(req, aq=_make_aq(pm25=None, is_ground=False))
    assert res.geometry_available is True
    assert res.comparison_supported is False
    assert res.status == "unavailable"
    assert res.exposure_status == "unavailable"
    assert res.recommended_route_name is None
    for r in res.routes:
        assert r.distance_km in (10.0, 11.0)
        assert r.avg_segment_pm25 is None
        assert r.relative_exposure_score is None
        assert r.weighted_route_score is None
        assert r.is_recommended is False


# 5. Missing individual pollution samples do not become zero
def test_missing_individual_pollution_samples_excluded_never_zeroed():
    # 2 valid samples (100, 100) + 1 None sample -> average MUST be 100.0, NOT (100+100+0)/3 = 66.7
    req = RouteOptionRequest(
        mode="lower_exposure",
        candidate_routes=[
            _sample_provider_route(
                "Partial Samples Route",
                "bus",
                12.0,
                30.0,
                [(19.07, 72.87), (19.12, 72.90)],
                [
                    RoutePollutionSampleInput(pm25=100.0, duration_minutes=10.0, source="station_a", observation_type="measured"),
                    RoutePollutionSampleInput(pm25=None, duration_minutes=10.0, source="station_b", observation_type="measured"),
                    RoutePollutionSampleInput(pm25=100.0, duration_minutes=10.0, source="station_c", observation_type="measured"),
                ],
            ),
            # Below 50% coverage (only 1 of 3 valid) -> MUST be unavailable, never 0-filled
            _sample_provider_route(
                "Too Sparse Route",
                "petrol_car",
                12.0,
                30.0,
                [(19.07, 72.87), (19.12, 72.90)],
                [
                    RoutePollutionSampleInput(pm25=100.0, duration_minutes=10.0, source="station_a", observation_type="measured"),
                    RoutePollutionSampleInput(pm25=None, duration_minutes=10.0, source="station_b", observation_type="measured"),
                    RoutePollutionSampleInput(pm25=None, duration_minutes=10.0, source="station_c", observation_type="measured"),
                ],
            ),
        ],
    )
    res = evaluate_route_comparison(req)
    by_name = {r.route_name: r for r in res.routes}
    assert by_name["Partial Samples Route"].avg_segment_pm25 == 100.0
    assert by_name["Partial Samples Route"].valid_sample_count == 2
    assert by_name["Partial Samples Route"].missing_sample_count == 1
    assert by_name["Partial Samples Route"].exposure_status == "estimated"

    assert by_name["Too Sparse Route"].avg_segment_pm25 is None
    assert by_name["Too Sparse Route"].relative_exposure_score is None
    assert by_name["Too Sparse Route"].exposure_status == "unavailable"
    # Cannot crown a winner when only 1 route has valid exposure
    assert res.comparison_supported is False
    assert res.recommended_route_name is None


# 6, 7, 8. Validation rejects invalid coordinates, negative distance/duration, NaN/Inf via schema & API
def test_validation_rejects_bad_coordinates_negative_values_and_nonfinite_numbers():
    # Out-of-bounds coordinates
    with pytest.raises(ValidationError):
        RouteOptionRequest(lat=95.0, lon=72.8)
    with pytest.raises(ValidationError):
        RouteOptionRequest(origin_lat=19.0, origin_lon=190.0)
    # Unpaired coordinate
    with pytest.raises(ValidationError):
        RouteOptionRequest(origin_lat=19.0)
    # Invalid coordinate inside ProvidedRouteInput geometry
    with pytest.raises(ValidationError):
        ProvidedRouteInput(
            route_name="Bad Geom",
            transport_mode="bus",
            distance_km=5.0,
            duration_minutes=15.0,
            geometry_coordinates=[(19.0, 72.8), (-120.0, 72.8)],
            geometry_source="openrouteservice",
        )
    # Negative distance & duration
    with pytest.raises(ValidationError):
        RouteOptionRequest(distance_km=-5.0)
    with pytest.raises(ValidationError):
        ProvidedRouteInput(
            route_name="Neg Dur",
            transport_mode="bus",
            distance_km=5.0,
            duration_minutes=-10.0,
            geometry_coordinates=[(19.0, 72.8), (19.1, 72.9)],
            geometry_source="openrouteservice",
        )
    # NaN / Inf in request & sample
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            RouteOptionRequest(distance_km=bad)
        with pytest.raises(ValidationError):
            RoutePollutionSampleInput(pm25=bad)

    # HTTP 422 checks on /api/routes/compare
    client = TestClient(main_mod.app)
    for bad_body in (
        {"city_id": "mumbai", "distance_km": -3.0},
        {"city_id": "mumbai", "lat": 100.0, "lon": 72.8},
        {"city_id": "mumbai", "lat": 19.0},
        {"city_id": "mumbai", "mode": "invalid_mode"},
    ):
        r = client.post("/api/routes/compare", json=bad_body)
        assert r.status_code == 422


# 9 & 11. Valid pollution samples produce documented weighted math with NO unsupported multipliers
def test_weighted_concentration_duration_calculation_and_no_unsupported_multipliers():
    # Segment 1: 80 ug/m3 for 20 min; Segment 2: 140 ug/m3 for 10 min
    # Weighted avg PM2.5 = (80*20 + 140*10) / 30 = 3000 / 30 = 100.0 ug/m3
    # Total duration = 30 min = 0.5 h -> concentration-duration indicator = 100.0 * 0.5 = 50.0 (NO *1.28 / *0.86 / *0.62)
    req = RouteOptionRequest(
        mode="lower_exposure",
        candidate_routes=[
            _sample_provider_route(
                "Measured Highway",
                "petrol_car",
                10.0,
                30.0,
                [(19.07, 72.87), (19.12, 72.90)],
                [
                    RoutePollutionSampleInput(pm25=80.0, duration_minutes=20.0, source="cpcb_station", observation_type="measured", timestamp_ist="2026-11-28T01:00:00+05:30"),
                    RoutePollutionSampleInput(pm25=140.0, duration_minutes=10.0, source="cpcb_station", observation_type="measured", timestamp_ist="2026-11-28T01:15:00+05:30"),
                ],
            ),
            _sample_provider_route(
                "Measured Secondary",
                "metro",
                11.0,
                36.0,
                [(19.07, 72.87), (19.13, 72.91)],
                [
                    RoutePollutionSampleInput(pm25=60.0, duration_minutes=36.0, source="cams_model", observation_type="modelled", forecast_horizon="+1h"),
                ],
            ),
        ],
    )
    res = evaluate_route_comparison(req)
    assert res.comparison_supported is True
    assert res.status == "supported"
    by_name = {r.route_name: r for r in res.routes}

    r1 = by_name["Measured Highway"]
    assert r1.avg_segment_pm25 == 100.0
    assert r1.relative_exposure_score == 50.0
    assert r1.exposure_status == "measured"

    r2 = by_name["Measured Secondary"]
    assert r2.avg_segment_pm25 == 60.0
    assert r2.relative_exposure_score == round(60.0 * (36.0 / 60.0), 1)
    assert r2.exposure_status == "modelled"
    assert res.recommended_route_name == "Measured Secondary"


# 10. Source provenance preserved through live API endpoint (with null serialization, no fake 75.0)
def test_api_routes_compare_preserves_provenance_and_null_serialization():
    client = TestClient(main_mod.app)

    async def _fake_missing_aq(*_args, **_kwargs):
        return _make_aq(pm25=None, is_ground=False, ts=None)

    with patch("app.main._resolve_aq", side_effect=_fake_missing_aq):
        r = client.post(
            "/api/routes/compare",
            json={
                "city_id": "mumbai",
                "origin_lat": 19.0760,
                "origin_lon": 72.8777,
                "destination_lat": 19.1500,
                "destination_lon": 72.9000,
                "mode": "balanced",
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["comparison_supported"] is False
    assert body["geometry_available"] is False
    assert body["distance_source"] == "straight_line_estimate"
    assert body["pollution_source"] == "unavailable"
    assert body["reference_background_pm25"] is None
    assert body["recommended_route_name"] is None
    assert body["routes"][0]["relative_exposure_score"] is None
    assert body["routes"][0]["duration_minutes"] is None
    assert body["routes"][0]["geometry_coordinates"] is None
