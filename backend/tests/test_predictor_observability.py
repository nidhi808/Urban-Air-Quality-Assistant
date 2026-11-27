"""Focused observability and fallback-distinction tests for outdoor PM2.5 forecasting."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from unittest.mock import patch

import app.ml.predictor as predictor
from app.circuit_breaker import CircuitBreakerRegistry
from app.data_providers import aggregator
from app.data_providers.validator import IST
from app.schemas import HourlyForecastPoint, PollutantSet, WeatherSnapshot


def _reset_predictor_state() -> None:
    predictor._OUTDOOR_BUNDLE = None
    predictor._OUTDOOR_BUNDLE_CACHE_KEY = None
    predictor._OUTDOOR_BUNDLE_FAILURE_KEY = None
    predictor._MISSING_ARTIFACT_LOGGED_PATHS.clear()


def _make_hourly_points(past_count: int = 26, future_count: int = 24) -> list[HourlyForecastPoint]:
    now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
    points: list[HourlyForecastPoint] = []
    for i in range(past_count - 1, -1, -1):
        ts = now - timedelta(hours=i)
        points.append(
            HourlyForecastPoint(
                timestamp_ist=ts.strftime("%Y-%m-%dT%H:00"),
                hour_label=ts.strftime("%H:00"),
                pm25=58.0 + (i % 5),
                temperature_c=27.0,
                relative_humidity_pct=60.0,
                wind_speed_kmh=8.5,
                surface_pressure_hpa=1012.0,
                precipitation_mm=0.0,
            )
        )
    for i in range(1, future_count + 1):
        ts = now + timedelta(hours=i)
        points.append(
            HourlyForecastPoint(
                timestamp_ist=ts.strftime("%Y-%m-%dT%H:00"),
                hour_label=ts.strftime("%H:00"),
                pm25=64.0,
                temperature_c=27.0,
                relative_humidity_pct=60.0,
                wind_speed_kmh=8.5,
                surface_pressure_hpa=1012.0,
                precipitation_mm=0.0,
            )
        )
    return points


def _make_weather() -> WeatherSnapshot:
    return WeatherSnapshot(
        temperature_c=27.0,
        relative_humidity_pct=60.0,
        wind_speed_kmh=8.5,
        surface_pressure_hpa=1012.0,
        precipitation_mm=0.0,
    )


def test_predictor_missing_artifact_logs_once_and_hides_internals(tmp_path, caplog):
    _reset_predictor_state()
    pts = _make_hourly_points()
    wx = _make_weather()

    with patch.object(predictor, "ARTIFACTS_DIR", tmp_path), caplog.at_level(
        logging.WARNING, logger="app.ml.predictor"
    ):
        res1 = predictor.predict_pm25_horizons("mumbai", 60.0, wx, pts)
        res2 = predictor.predict_pm25_horizons("mumbai", 60.0, wx, pts)

    assert res1.model_name == "anchored_cams_meteorology_baseline"
    assert res1.confidence_note.startswith(
        "Fallback CAMS + wind stagnation trajectory (trained ML model unavailable)."
    )
    assert str(tmp_path) not in res1.confidence_note
    assert len(caplog.records) == 1
    assert "city_id=mumbai" in caplog.records[0].message
    assert "reason=artifact_missing" in caplog.records[0].message
    assert res2.model_name == "anchored_cams_meteorology_baseline"


def test_predictor_insufficient_history_logs_distinct_reason(caplog):
    _reset_predictor_state()
    pts = _make_hourly_points(past_count=8, future_count=24)
    wx = _make_weather()

    with caplog.at_level(logging.WARNING, logger="app.ml.predictor"):
        res = predictor.predict_pm25_horizons("pune", 55.0, wx, pts)

    assert res.model_name == "anchored_cams_meteorology_baseline"
    assert res.confidence_note.startswith(
        "Fallback CAMS + wind stagnation trajectory (insufficient recent CAMS history for ML features)."
    )
    assert len(caplog.records) == 1
    assert "city_id=pune" in caplog.records[0].message
    assert "reason=insufficient_history" in caplog.records[0].message
    assert "past_points=8" in caplog.records[0].message


def test_predictor_artifact_load_exception_logs_traceback_once_without_leaking(tmp_path, caplog):
    _reset_predictor_state()
    bad_file = tmp_path / "pm25_forecaster.joblib"
    bad_file.write_bytes(b"corrupted-not-a-joblib-payload")
    pts = _make_hourly_points()
    wx = _make_weather()
    secret_detail = "secret-internal-pickle-marker:/var/private/model"

    with patch.object(predictor, "ARTIFACTS_DIR", tmp_path), patch(
        "joblib.load", side_effect=RuntimeError(secret_detail)
    ) as mock_load, caplog.at_level(logging.ERROR, logger="app.ml.predictor"):
        res1 = predictor.predict_pm25_horizons("delhi", 180.0, wx, pts)
        res2 = predictor.predict_pm25_horizons("delhi", 180.0, wx, pts)

    assert mock_load.call_count == 1
    assert res1.model_name == "anchored_cams_meteorology_baseline"
    assert res1.confidence_note.startswith(
        "Fallback CAMS + wind stagnation trajectory (trained ML model unavailable)."
    )
    assert secret_detail not in res1.confidence_note
    assert "RuntimeError" not in res1.confidence_note
    assert len(caplog.records) == 1
    assert "city_id=delhi" in caplog.records[0].message
    assert "reason=artifact_load_failed" in caplog.records[0].message
    assert caplog.records[0].exc_info is not None
    assert secret_detail in caplog.text
    assert res2.model_name == "anchored_cams_meteorology_baseline"


def test_predictor_inference_exception_logs_traceback_and_hides_internals(caplog):
    _reset_predictor_state()
    pts = _make_hourly_points()
    wx = _make_weather()
    secret_detail = "internal-feature-shape-mismatch-42"

    with patch.object(
        predictor, "build_forecast_features", side_effect=ValueError(secret_detail)
    ), caplog.at_level(logging.ERROR, logger="app.ml.predictor"):
        res = predictor.predict_pm25_horizons("bengaluru", 45.0, wx, pts)

    assert res.model_name == "anchored_cams_meteorology_baseline"
    assert res.confidence_note.startswith(
        "Fallback CAMS + wind stagnation trajectory (ML inference unavailable for current input)."
    )
    assert secret_detail not in res.confidence_note
    assert "ValueError" not in res.confidence_note
    assert len(caplog.records) == 1
    assert "city_id=bengaluru" in caplog.records[0].message
    assert "reason=inference_failed" in caplog.records[0].message
    assert caplog.records[0].exc_info is not None
    assert secret_detail in caplog.text


def test_predictor_successful_xgboost_inference_preserves_identity(caplog):
    _reset_predictor_state()
    pts = _make_hourly_points()
    wx = _make_weather()

    with caplog.at_level(logging.WARNING, logger="app.ml.predictor"):
        res = predictor.predict_pm25_horizons("mumbai", 60.0, wx, pts)

    assert res.model_name.startswith("v2.0.0 XGBoost (delta")
    assert res.validation_summary is not None
    assert res.validation_summary["version"] == "2.0.0"
    assert "Trained on multi-year Open-Meteo CAMS + ERA5 archives" in res.confidence_note
    assert len(caplog.records) == 0


def test_aggregator_validation_flag_propagation_and_cache_retention():
    async def _run():
        mem_cache: dict[str, str] = {}

        async def _fake_get(key: str):
            return mem_cache.get(key)

        async def _fake_set(key: str, val: str, ttl_seconds: int = 600):
            mem_cache[key] = val

        wx = _make_weather()
        cams_pol = PollutantSet(pm25=61.0, pm10=110.0, no2=42.0)
        short_pts = _make_hourly_points(past_count=4, future_count=24)
        full_pts = _make_hourly_points(past_count=26, future_count=24)

        async def _fail_provider(*_args, **_kwargs):
            raise RuntimeError("offline")

        async def _ok_open_meteo_short(*_args, **_kwargs):
            return (cams_pol, wx, short_pts, [])

        async def _ok_open_meteo_full(*_args, **_kwargs):
            return (cams_pol, wx, full_pts, [])

        # 1. Fallback path: insufficient history -> fallback flag present and preserved across 600s cache hit
        _reset_predictor_state()
        with patch.object(aggregator, "CIRCUITS", CircuitBreakerRegistry()), patch.object(
            aggregator, "cache_get", side_effect=_fake_get
        ), patch.object(aggregator, "cache_set", side_effect=_fake_set), patch.object(
            aggregator, "fetch_open_meteo_context", side_effect=_ok_open_meteo_short
        ), patch.object(
            aggregator, "fetch_cpcb_ogd_stations", side_effect=_fail_provider
        ), patch.object(
            aggregator, "fetch_openaq_nearby_stations", side_effect=_fail_provider
        ), patch.object(
            aggregator, "fetch_waqi_station", side_effect=_fail_provider
        ), patch.object(
            aggregator, "fetch_waqi_regional_bounds", side_effect=_fail_provider
        ):
            first = await aggregator.get_city_air_quality("mumbai", force_refresh=True)
            cached = await aggregator.get_city_air_quality("mumbai", force_refresh=False)

        expected_flag = (
            "Outdoor forecast fallback active: serving CAMS + wind stagnation baseline instead of trained XGBoost model."
        )
        assert first.ml_forecast.model_name == "anchored_cams_meteorology_baseline"
        assert "insufficient recent CAMS history" in first.ml_forecast.confidence_note
        assert expected_flag in first.validation_flags
        assert cached.ml_forecast.model_name == first.ml_forecast.model_name
        assert cached.ml_forecast.confidence_note == first.ml_forecast.confidence_note
        assert expected_flag in cached.validation_flags

        # 2. Successful XGBoost path: fallback flag must NOT be added
        _reset_predictor_state()
        mem_cache.clear()
        with patch.object(aggregator, "CIRCUITS", CircuitBreakerRegistry()), patch.object(
            aggregator, "cache_get", side_effect=_fake_get
        ), patch.object(aggregator, "cache_set", side_effect=_fake_set), patch.object(
            aggregator, "fetch_open_meteo_context", side_effect=_ok_open_meteo_full
        ), patch.object(
            aggregator, "fetch_cpcb_ogd_stations", side_effect=_fail_provider
        ), patch.object(
            aggregator, "fetch_openaq_nearby_stations", side_effect=_fail_provider
        ), patch.object(
            aggregator, "fetch_waqi_station", side_effect=_fail_provider
        ), patch.object(
            aggregator, "fetch_waqi_regional_bounds", side_effect=_fail_provider
        ):
            ml_ok = await aggregator.get_city_air_quality("mumbai", force_refresh=True)

        assert ml_ok.ml_forecast.model_name.startswith("v2.0.0 XGBoost (delta")
        assert expected_flag not in ml_ok.validation_flags

    asyncio.run(_run())
