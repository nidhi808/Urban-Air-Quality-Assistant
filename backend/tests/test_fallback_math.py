"""Regression tests for Milestone 1 Work Package 2: outdoor fallback timestamp alignment, numeric safety, and provenance."""

from __future__ import annotations

import asyncio
import json
import math
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import app.ml.predictor as predictor
from app.circuit_breaker import CircuitBreakerRegistry
from app.data_providers import aggregator
from app.data_providers.validator import IST
from app.schemas import HourlyForecastPoint, PollutantSet, StationMetadata, WeatherSnapshot


def _reset_predictor_state() -> None:
    predictor._OUTDOOR_BUNDLE = None
    predictor._OUTDOOR_BUNDLE_CACHE_KEY = None
    predictor._OUTDOOR_BUNDLE_FAILURE_KEY = None
    predictor._MISSING_ARTIFACT_LOGGED_PATHS.clear()


def _pt(ts_str: str, pm25: float | None) -> HourlyForecastPoint:
    return HourlyForecastPoint(
        timestamp_ist=ts_str,
        hour_label=ts_str[-5:],
        pm25=pm25,
        temperature_c=26.0,
        relative_humidity_pct=60.0,
        wind_speed_kmh=9.0,
        surface_pressure_hpa=1012.0,
        precipitation_mm=0.0,
    )


def _wx() -> WeatherSnapshot:
    return WeatherSnapshot(
        temperature_c=26.0,
        relative_humidity_pct=60.0,
        wind_speed_kmh=9.0,
        surface_pressure_hpa=1012.0,
        precipitation_mm=0.0,
        inversion_risk="moderate",
    )


def _assert_json_finite(summary) -> None:
    dumped = summary.model_dump_json()
    parsed = json.loads(dumped)
    for field in ("horizon_1h_pm25", "horizon_6h_pm25", "horizon_24h_pm25"):
        val = parsed[field]
        if val is not None:
            assert isinstance(val, (int, float))
            assert math.isfinite(val)
            assert val >= 0.0


# ---------------------------------------------------------------------------
# 1. Timestamp Alignment Tests
# ---------------------------------------------------------------------------

def test_fallback_complete_hourly_sequence_matches_exact_targets():
    _reset_predictor_state()
    ref = datetime(2026, 11, 28, 10, 15, tzinfo=IST)
    anchor = datetime(2026, 11, 28, 10, 0, tzinfo=IST)
    # Only 2 past points -> forces insufficient_history fallback deterministically
    pts = [_pt((anchor + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00"), 100.0 + h) for h in range(-1, 25)]

    res = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=50.0,
        weather=_wx(),
        hourly_points=pts,
        current_source_tier="ground_station",
        reference_time=ref,
    )
    assert res.model_name == "anchored_cams_meteorology_baseline"
    assert res.horizon_1h_pm25 == 101.0
    assert res.horizon_6h_pm25 == 106.0
    assert res.horizon_24h_pm25 == 124.0
    vs = res.validation_summary
    assert vs["target_timestamps_ist"]["1h"] == (anchor + timedelta(hours=1)).isoformat(timespec="minutes")
    assert vs["target_timestamps_ist"]["6h"] == (anchor + timedelta(hours=6)).isoformat(timespec="minutes")
    assert vs["target_timestamps_ist"]["24h"] == (anchor + timedelta(hours=24)).isoformat(timespec="minutes")
    assert vs["available_horizons"] == [1, 6, 24]
    assert vs["unavailable_horizons"] == []
    _assert_json_finite(res)


def test_fallback_missing_intermediate_hour_does_not_shift_targets():
    _reset_predictor_state()
    anchor = datetime(2026, 11, 28, 10, 0, tzinfo=IST)
    # Drop hour +3 so array index [5] is +7h, NOT +6h, and index [23] is missing
    pts = [
        _pt((anchor + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00"), 100.0 + h)
        for h in range(1, 25)
        if h != 3
    ]
    res = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=50.0,
        weather=_wx(),
        hourly_points=pts,
        current_source_tier="ground_station",
        reference_time=anchor,
    )
    assert res.horizon_1h_pm25 == 101.0
    assert res.horizon_6h_pm25 == 106.0
    assert res.horizon_24h_pm25 == 124.0
    _assert_json_finite(res)


def test_fallback_missing_individual_target_timestamps_are_explicitly_none():
    _reset_predictor_state()
    anchor = datetime(2026, 11, 28, 10, 0, tzinfo=IST)

    for missing_h in (1, 6, 24):
        pts = [
            _pt((anchor + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00"), 80.0 + h)
            for h in range(1, 25)
            if h != missing_h
        ]
        res = predictor.predict_pm25_horizons(
            "delhi",
            current_pm25=90.0,
            weather=_wx(),
            hourly_points=pts,
            current_source_tier="ground_station",
            reference_time=anchor,
        )
        expected = {1: 81.0, 6: 86.0, 24: 104.0}
        expected[missing_h] = None
        assert res.horizon_1h_pm25 == expected[1]
        assert res.horizon_6h_pm25 == expected[6]
        assert res.horizon_24h_pm25 == expected[24]
        assert missing_h in res.validation_summary["unavailable_horizons"]
        assert f"+{missing_h}h" in res.confidence_note
        _assert_json_finite(res)


def test_fallback_unsorted_and_short_future_points():
    _reset_predictor_state()
    anchor = datetime(2026, 11, 28, 10, 0, tzinfo=IST)
    # Fewer than 24 future points (+1..+12 only), in reversed order
    pts = [
        _pt((anchor + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00"), 40.0 + h)
        for h in range(12, 0, -1)
    ]
    res = predictor.predict_pm25_horizons(
        "pune",
        current_pm25=50.0,
        weather=_wx(),
        hourly_points=pts,
        current_source_tier="ground_station",
        reference_time=anchor,
    )
    assert res.horizon_1h_pm25 == 41.0
    assert res.horizon_6h_pm25 == 46.0
    # Must NEVER silently substitute +12h for +24h
    assert res.horizon_24h_pm25 is None
    assert res.horizon_24h_category is None
    assert res.validation_summary["unavailable_horizons"] == [24]
    _assert_json_finite(res)


def test_fallback_timezone_aware_naive_and_duplicate_timestamps():
    _reset_predictor_state()
    anchor_ist = datetime(2026, 11, 28, 10, 0, tzinfo=IST)
    anchor_naive = datetime(2026, 11, 28, 10, 0)

    # Mix UTC Z, explicit +05:30, and duplicate timestamps
    pts_aware = [
        _pt((anchor_ist + timedelta(hours=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), 31.0),
        _pt((anchor_ist + timedelta(hours=1)).isoformat(), 99.0),  # duplicate -> ignored
        _pt((anchor_ist + timedelta(hours=6)).isoformat(), 36.0),
        _pt((anchor_ist + timedelta(hours=24)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), 54.0),
    ]
    res_aware = predictor.predict_pm25_horizons(
        "nashik",
        current_pm25=70.0,
        weather=_wx(),
        hourly_points=pts_aware,
        current_source_tier="ground_station",
        reference_time=anchor_ist.astimezone(timezone.utc),
    )
    assert res_aware.horizon_1h_pm25 == 31.0
    assert res_aware.horizon_6h_pm25 == 36.0
    assert res_aware.horizon_24h_pm25 == 54.0

    # Naive timestamps and naive reference_time interpreted in IST
    pts_naive = [
        _pt((anchor_naive + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00"), 20.0 + h)
        for h in (1, 6, 24)
    ]
    res_naive = predictor.predict_pm25_horizons(
        "nashik",
        current_pm25=70.0,
        weather=_wx(),
        hourly_points=pts_naive,
        current_source_tier="ground_station",
        reference_time=anchor_naive,
    )
    assert res_naive.horizon_1h_pm25 == 21.0
    assert res_naive.horizon_6h_pm25 == 26.0
    assert res_naive.horizon_24h_pm25 == 44.0
    _assert_json_finite(res_naive)


# ---------------------------------------------------------------------------
# 2. Non-Finite & Invalid PM2.5 Handling Tests
# ---------------------------------------------------------------------------

def test_fallback_numeric_validation_zero_extreme_and_nonfinite():
    _reset_predictor_state()
    anchor = datetime(2026, 11, 28, 10, 0, tzinfo=IST)

    # Zero and unusually high finite PM2.5 must be preserved (no arbitrary 2.0 floor or 1500 clamp)
    pts_extremes = [
        _pt((anchor + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00"), 0.0),
        _pt((anchor + timedelta(hours=6)).strftime("%Y-%m-%dT%H:00"), 1850.0),
        _pt((anchor + timedelta(hours=24)).strftime("%Y-%m-%dT%H:00"), 12.4),
    ]
    res_ext = predictor.predict_pm25_horizons(
        "delhi",
        current_pm25=0.0,
        weather=_wx(),
        hourly_points=pts_extremes,
        current_source_tier="cams_model",
        reference_time=anchor,
    )
    assert res_ext.horizon_1h_pm25 == 0.0
    assert res_ext.horizon_6h_pm25 == 1110.0  # (0.40 * 0.0 + 0.60 * 1850.0) * 1.0
    assert res_ext.horizon_24h_pm25 == 10.5   # (0.15 * 0.0 + 0.85 * 12.4) * 1.0 = 10.54 -> 10.5
    _assert_json_finite(res_ext)

    # Unblended extreme value preserved exactly
    res_ext_unblended = predictor.predict_pm25_horizons(
        "delhi",
        current_pm25=200.0,
        weather=_wx(),
        hourly_points=pts_extremes,
        current_source_tier="ground_station",
        reference_time=anchor,
    )
    assert res_ext_unblended.horizon_1h_pm25 == 0.0
    assert res_ext_unblended.horizon_6h_pm25 == 1850.0
    _assert_json_finite(res_ext_unblended)

    # Invalid current_pm25 (NaN, Inf, -Inf, negative, None) with valid CAMS future values
    for bad_curr in (None, float("nan"), float("inf"), float("-inf"), -12.0):
        res_bad_curr = predictor.predict_pm25_horizons(
            "mumbai",
            current_pm25=bad_curr,
            weather=_wx(),
            hourly_points=pts_extremes,
            current_source_tier="cams_model",
            reference_time=anchor,
        )
        assert res_bad_curr.horizon_1h_pm25 == 0.0
        assert res_bad_curr.horizon_6h_pm25 == 1850.0
        assert res_bad_curr.horizon_24h_pm25 == 12.4
        assert res_bad_curr.validation_summary["blending_applied"] is False
        _assert_json_finite(res_bad_curr)

    # Valid current_pm25 with invalid CAMS future values -> affected horizons must be None (never fabricated)
    pts_bad_cams = [
        _pt((anchor + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00"), float("nan")),
        _pt((anchor + timedelta(hours=6)).strftime("%Y-%m-%dT%H:00"), float("inf")),
        _pt((anchor + timedelta(hours=24)).strftime("%Y-%m-%dT%H:00"), -5.0),
    ]
    res_bad_cams = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=75.0,
        weather=_wx(),
        hourly_points=pts_bad_cams,
        current_source_tier="cams_model",
        reference_time=anchor,
    )
    assert res_bad_cams.horizon_1h_pm25 is None
    assert res_bad_cams.horizon_6h_pm25 is None
    assert res_bad_cams.horizon_24h_pm25 is None
    assert res_bad_cams.validation_summary["unavailable_horizons"] == [1, 6, 24]
    _assert_json_finite(res_bad_cams)

    # Both current and CAMS invalid -> all None, valid JSON
    res_both_bad = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=float("nan"),
        weather=_wx(),
        hourly_points=pts_bad_cams,
        current_source_tier="ground_station",
        reference_time=anchor,
    )
    assert res_both_bad.horizon_1h_pm25 is None
    assert res_both_bad.horizon_6h_pm25 is None
    assert res_both_bad.horizon_24h_pm25 is None
    _assert_json_finite(res_both_bad)


# ---------------------------------------------------------------------------
# 3. Ground Station vs CAMS Source Provenance Tests
# ---------------------------------------------------------------------------

def test_fallback_source_provenance_prevents_ground_cams_mixing():
    _reset_predictor_state()
    anchor = datetime(2026, 11, 28, 10, 0, tzinfo=IST)
    pts = [
        _pt((anchor + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00"), 40.0),
        _pt((anchor + timedelta(hours=6)).strftime("%Y-%m-%dT%H:00"), 50.0),
        _pt((anchor + timedelta(hours=24)).strftime("%Y-%m-%dT%H:00"), 60.0),
    ]

    # 1. Ground-station current reading (200.0) must NOT be blended with CAMS future values (40, 50, 60)
    res_ground = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=200.0,
        weather=_wx(),
        hourly_points=pts,
        current_source_tier="ground_station",
        reference_time=anchor,
    )
    assert res_ground.model_name == "anchored_cams_meteorology_baseline"
    assert res_ground.horizon_1h_pm25 == 40.0
    assert res_ground.horizon_6h_pm25 == 50.0
    assert res_ground.horizon_24h_pm25 == 60.0
    assert res_ground.validation_summary["blending_applied"] is False
    assert res_ground.validation_summary["current_source_tier"] == "ground_station"
    assert "not blended" in res_ground.confidence_note.lower()

    # 2. CAMS-derived current reading (200.0) IS same-regime -> anchored CAMS trajectory blend applies
    res_cams = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=200.0,
        weather=_wx(),
        hourly_points=pts,
        current_source_tier="cams_model",
        reference_time=anchor,
    )
    assert res_cams.horizon_1h_pm25 == round(0.72 * 200.0 + 0.28 * 40.0, 1)  # 155.2
    assert res_cams.horizon_6h_pm25 == round(0.40 * 200.0 + 0.60 * 50.0, 1)  # 110.0
    assert res_cams.horizon_24h_pm25 == round(0.15 * 200.0 + 0.85 * 60.0, 1)  # 81.0
    assert res_cams.validation_summary["blending_applied"] is True
    assert res_cams.validation_summary["current_source_tier"] == "cams_model"

    # 3. Missing source metadata (None) -> no unsupported blending + explicit provenance disclosure
    res_unknown = predictor.predict_pm25_horizons(
        "mumbai",
        current_pm25=200.0,
        weather=_wx(),
        hourly_points=pts,
        current_source_tier=None,
        reference_time=anchor,
    )
    assert res_unknown.horizon_1h_pm25 == 40.0
    assert res_unknown.horizon_6h_pm25 == 50.0
    assert res_unknown.horizon_24h_pm25 == 60.0
    assert res_unknown.validation_summary["blending_applied"] is False
    assert res_unknown.validation_summary["current_source_tier"] == "unknown"
    assert "provenance unavailable" in res_unknown.confidence_note.lower()


def test_aggregator_surfaces_ground_station_separation_and_unavailable_horizon_flags():
    async def _run():
        now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
        # Missing +24h future timestamp, ground station active with PM2.5 = 190.0
        pts = [
            _pt((now + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00"), 45.0)
            for h in (1, 6)
        ]
        ground_pol = PollutantSet(pm25=190.0, pm10=220.0, no2=55.0)
        ground_st = StationMetadata(
            station_id="st1",
            station_name="Bandra Test Station",
            provider="OpenAQ v3",
            distance_km=1.2,
            latitude=19.06,
            longitude=72.83,
        )
        wx = _wx()
        cams_pol = PollutantSet(pm25=42.0, pm10=90.0, no2=30.0)

        async def _ok_om(*_a, **_kw):
            return (cams_pol, wx, pts, [])

        async def _ok_oaq(*_a, **_kw):
            from app.schemas import FreshnessStatus
            return [(ground_st, ground_pol, now, FreshnessStatus.LIVE, 10, [])]

        async def _none_async(*_a, **_kw):
            return []

        async def _none_waqi(*_a, **_kw):
            return None

        async def _cache_miss(*_a, **_kw):
            return None

        async def _cache_noop(*_a, **_kw):
            return None

        _reset_predictor_state()
        with patch.object(aggregator, "CIRCUITS", CircuitBreakerRegistry()), patch.object(
            aggregator, "cache_get", side_effect=_cache_miss
        ), patch.object(aggregator, "cache_set", side_effect=_cache_noop), patch.object(
            aggregator, "fetch_open_meteo_context", side_effect=_ok_om
        ), patch.object(
            aggregator, "fetch_cpcb_ogd_stations", side_effect=_none_async
        ), patch.object(
            aggregator, "fetch_openaq_nearby_stations", side_effect=_ok_oaq
        ), patch.object(
            aggregator, "fetch_waqi_station", side_effect=_none_waqi
        ), patch.object(
            aggregator, "fetch_waqi_regional_bounds", side_effect=_none_async
        ):
            overview = await aggregator.get_city_air_quality("mumbai", force_refresh=True)

        assert overview.ml_forecast.model_name == "anchored_cams_meteorology_baseline"
        assert overview.ml_forecast.horizon_1h_pm25 == 45.0  # Unblended CAMS (NOT blended with 190.0!)
        assert overview.ml_forecast.horizon_6h_pm25 == 45.0
        assert overview.ml_forecast.horizon_24h_pm25 is None
        joined_flags = " ".join(overview.validation_flags)
        assert "no cross-regime blending" in joined_flags.lower()
        assert "+24h" in joined_flags

    asyncio.run(_run())
