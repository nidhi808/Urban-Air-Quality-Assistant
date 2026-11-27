"""Regression tests for Milestone 1 Work Package 3: RAG forecast identity & /api/ml/metrics transparency."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from fastapi.testclient import TestClient

import app.main as main_mod
from app.engines.routine_planner import default_mumbai_family, generate_clean_air_action_plan
from app.rag.assistant import _describe_forecast_identity, answer_clean_air_question
from app.schemas import (
    AirQualityOverview,
    DataSourceTier,
    FreshnessStatus,
    MLForecastSummary,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


def _make_aq(ml_forecast: MLForecastSummary, *, is_ground: bool = True) -> AirQualityOverview:
    return AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.GROUND_STATION if is_ground else DataSourceTier.CAMS_MODEL,
        freshness=FreshnessStatus.LIVE if is_ground else FreshnessStatus.FORECAST,
        is_ground_measured=is_ground,
        station=StationMetadata(
            station_name="Bandra CPCB Station" if is_ground else "Mumbai Atmospheric Grid (CAMS)",
            provider="OpenAQ v3" if is_ground else "Open-Meteo CAMS Model",
            distance_km=1.4 if is_ground else 0.0,
        ),
        pollutants=PollutantSet(pm25=92.0 if is_ground else 48.0, pm10=145.0, no2=42.0),
        naqi=207 if is_ground else 80,
        naqi_category="Poor" if is_ground else "Satisfactory",
        naqi_validity_note="Test fixture",
        weather=WeatherSnapshot(wind_speed_kmh=7.5, inversion_risk="moderate"),
        ml_forecast=ml_forecast,
    )


def test_rag_identifies_xgboost_when_active():
    async def _run():
        ml = MLForecastSummary(
            horizon_1h_pm25=49.0,
            horizon_6h_pm25=54.0,
            horizon_24h_pm25=47.0,
            horizon_1h_category="Satisfactory",
            horizon_6h_category="Satisfactory",
            horizon_24h_category="Satisfactory",
            model_name="v2.0.0 XGBoost (delta, +1h MAE 1.58 ug/m3)",
        )
        aq = _make_aq(ml, is_ground=True)
        prof = default_mumbai_family()
        plan = generate_clean_air_action_plan(aq, prof)

        mem_cache: dict[str, str] = {}

        async def _get(k: str):
            return mem_cache.get(k)

        async def _set(k: str, v: str, ttl_seconds: int = 180):
            mem_cache[k] = v

        with patch("app.rag.assistant.cache_get", side_effect=_get), patch(
            "app.rag.assistant.cache_set", side_effect=_set
        ):
            # Disable Gemini so deterministic grounded reply executes
            with patch("app.rag.assistant.get_settings") as mock_settings:
                mock_settings.return_value.gemini_api_key = ""
                res = await answer_clean_air_question("What is the air quality forecast?", aq, plan, prof)

        assert "XGBoost ML forecast" in res.answer
        assert "v2.0.0 XGBoost" in res.situation_summary
        assert "active XGBoost CAMS forecast" in res.confidence_level
        assert "physical monitoring station" in res.answer
        assert "Open-Meteo CAMS" in res.answer

    asyncio.run(_run())


def test_rag_identifies_fallback_and_never_claims_trained_ml():
    async def _run():
        ml = MLForecastSummary(
            horizon_1h_pm25=45.0,
            horizon_6h_pm25=52.0,
            horizon_24h_pm25=None,
            horizon_1h_category="Satisfactory",
            horizon_6h_category="Satisfactory",
            horizon_24h_category=None,
            model_name="anchored_cams_meteorology_baseline",
            confidence_note=(
                "Fallback CAMS + wind stagnation trajectory (trained ML model unavailable). "
                "Unblended Open-Meteo CAMS grid trajectory (physical ground-station PM2.5 is not blended with CAMS grid estimates). "
                "Unavailable horizon(s) due to missing/invalid target timestamp: +24h."
            ),
            validation_summary={"mode": "fallback", "unavailable_horizons": [24], "blending_applied": False},
        )
        aq = _make_aq(ml, is_ground=True)
        prof = default_mumbai_family()
        plan = generate_clean_air_action_plan(aq, prof)

        mem_cache: dict[str, str] = {}

        async def _get(k: str):
            return mem_cache.get(k)

        async def _set(k: str, v: str, ttl_seconds: int = 180):
            mem_cache[k] = v

        captured_prompts: list[str] = []

        def _fake_gemini(_key: str, _model: str, prompt: str) -> str:
            captured_prompts.append(prompt)
            return "Grounded Gemini summary for CAMS fallback."

        with patch("app.rag.assistant.cache_get", side_effect=_get), patch(
            "app.rag.assistant.cache_set", side_effect=_set
        ):
            # 1. Deterministic mode
            with patch("app.rag.assistant.get_settings") as mock_settings:
                mock_settings.return_value.gemini_api_key = ""
                det_res = await answer_clean_air_question("What is the forecast?", aq, plan, prof)

            # 2. Gemini prompt construction mode (clear cache for distinct question)
            with patch("app.rag.assistant.get_settings") as mock_settings, patch(
                "app.rag.assistant._call_gemini_sync", side_effect=_fake_gemini
            ):
                mock_settings.return_value.gemini_api_key = "dummy-key"
                mock_settings.return_value.gemini_model = "gemini-2.5-flash"
                gem_res = await answer_clean_air_question("How will PM2.5 change tomorrow?", aq, plan, prof)

        assert "anchored_cams_meteorology_baseline" in det_res.answer
        assert "NOT a trained ML prediction" in det_res.answer
        assert "Trained ML Forecast" not in det_res.answer
        assert "+24h = **Unavailable**" in det_res.answer
        assert "+24h" in det_res.answer
        assert "None ug/m3" not in det_res.answer
        assert "trained ML inactive" in det_res.confidence_level
        assert "trained ML models" not in det_res.confidence_level
        assert "physical monitoring station" in det_res.answer

        assert gem_res.used_gemini is True
        assert len(captured_prompts) == 1
        prompt = captured_prompts[0]
        assert "CAMS-based fallback forecast (anchored_cams_meteorology_baseline; NOT a trained ML prediction)" in prompt
        assert "+24h=Unavailable" in prompt
        assert "Trained ML Forecast" not in prompt

    asyncio.run(_run())


def test_rag_handles_missing_or_unknown_model_metadata_safely():
    ml_empty = MLForecastSummary(
        horizon_1h_pm25=None,
        horizon_6h_pm25=None,
        horizon_24h_pm25=None,
        model_name="",
    )
    aq_empty = _make_aq(ml_empty, is_ground=False)
    desc = _describe_forecast_identity(aq_empty)
    assert desc["kind"] == "unknown"
    assert desc["source_label"] == "Forecast source not available"
    assert desc["h1_txt"] == "Unavailable"
    assert desc["h6_txt"] == "Unavailable"
    assert desc["h24_txt"] == "Unavailable"
    assert desc["unavailable_horizons"] == [1, 6, 24]

    ml_unknown = MLForecastSummary(model_name="custom_unrecognized_tag")
    aq_unknown = _make_aq(ml_unknown, is_ground=False)
    desc_unknown = _describe_forecast_identity(aq_unknown)
    assert desc_unknown["kind"] == "unknown"
    assert "Unrecognized forecast source" in desc_unknown["source_label"]
    assert "XGBoost" not in desc_unknown["source_label"]


def test_metrics_endpoint_labels_offline_evaluation_and_preserves_compatibility():
    client = TestClient(main_mod.app)
    res = client.get("/api/ml/metrics")
    assert res.status_code == 200
    body = res.json()

    # Existing keys preserved
    assert body["outdoor_forecaster"] is not None
    assert body["indoor_estimator"] is not None
    assert body["indoor_estimator"]["synthetic_metrics_removed"] is True

    # Offline evaluation context explicitly added
    ctx = body["outdoor_evaluation_context"]
    assert ctx["evaluation_scope"] == "offline_historical_reanalysis"
    assert "offline" in ctx["applies_to_live_requests"].lower()
    assert "anchored_cams_meteorology_baseline" in ctx["applies_to_live_requests"]
    assert "chronological_test" in ctx["validation_methods"]
    assert "loco_validation" in ctx["validation_methods"]
