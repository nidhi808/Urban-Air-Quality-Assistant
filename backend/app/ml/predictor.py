"""PM2.5 forecasting inference wrapper (+1h, +6h, +24h).

Loads trained ML artifacts (`ml_artifacts/pm25_forecaster.joblib`) and executes
the EXACT same `build_forecast_features` pipeline used during training — strictly
on causal CAMS/ERA5 timeline observations so train/serve distributions never mix.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional, Tuple

import pandas as pd

from app.config import ROOT_DIR
from app.data_providers.validator import IST
from app.engines.naqi import compute_sub_index, naqi_category
from app.ml.features import FEATURE_COLUMNS, build_forecast_features
from app.schemas import HourlyForecastPoint, MLForecastSummary, WeatherSnapshot

logger = logging.getLogger(__name__)

ARTIFACTS_DIR = ROOT_DIR / "ml_artifacts"
_OUTDOOR_BUNDLE: Optional[Any] = None
_OUTDOOR_BUNDLE_CACHE_KEY: Optional[Tuple[str, int, int]] = None
_OUTDOOR_BUNDLE_FAILURE_KEY: Optional[Tuple[str, int, int]] = None
_MISSING_ARTIFACT_LOGGED_PATHS: set[str] = set()

_FALLBACK_CONFIDENCE_NOTES = {
    "artifact_missing": "Fallback CAMS + wind stagnation trajectory (trained ML model unavailable).",
    "artifact_load_failed": "Fallback CAMS + wind stagnation trajectory (trained ML model unavailable).",
    "insufficient_history": "Fallback CAMS + wind stagnation trajectory (insufficient recent CAMS history for ML features).",
    "inference_failed": "Fallback CAMS + wind stagnation trajectory (ML inference unavailable for current input).",
}


def _pm25_band(pm25: Optional[float]) -> Optional[str]:
    if pm25 is None:
        return None
    sub = compute_sub_index("pm25", pm25)
    return naqi_category(sub)


def _load_outdoor_bundle(model_path: Path, city_id: str) -> Optional[Any]:
    """Load and cache the trained outdoor bundle, logging load failures once per artifact state."""
    global _OUTDOOR_BUNDLE, _OUTDOOR_BUNDLE_CACHE_KEY, _OUTDOOR_BUNDLE_FAILURE_KEY

    stat = model_path.stat()
    file_key = (str(model_path), stat.st_mtime_ns, stat.st_size)

    if _OUTDOOR_BUNDLE is not None and _OUTDOOR_BUNDLE_CACHE_KEY == file_key:
        return _OUTDOOR_BUNDLE
    if _OUTDOOR_BUNDLE_FAILURE_KEY == file_key:
        return None

    try:
        import joblib

        bundle = joblib.load(model_path)
    except Exception:
        _OUTDOOR_BUNDLE = None
        _OUTDOOR_BUNDLE_CACHE_KEY = None
        _OUTDOOR_BUNDLE_FAILURE_KEY = file_key
        logger.exception(
            "Outdoor PM2.5 ML fallback activated: city_id=%s reason=artifact_load_failed artifact=%s",
            city_id,
            model_path.name,
        )
        return None

    _OUTDOOR_BUNDLE = bundle
    _OUTDOOR_BUNDLE_CACHE_KEY = file_key
    _OUTDOOR_BUNDLE_FAILURE_KEY = None
    return bundle


def _fallback_forecast(
    now_dt: datetime,
    current_pm25: Optional[float],
    weather: WeatherSnapshot,
    future_points: List[HourlyForecastPoint],
    reason: str,
) -> MLForecastSummary:
    def _pick(offset_idx: int) -> Optional[float]:
        if len(future_points) >= offset_idx:
            cams_val = future_points[offset_idx - 1].pm25
        elif future_points:
            cams_val = future_points[-1].pm25
        else:
            cams_val = current_pm25

        if cams_val is None:
            return None
        if current_pm25 is None:
            return round(cams_val, 1)

        weight = {1: 0.72, 6: 0.40, 24: 0.15}.get(offset_idx, 0.25)
        stagnation_factor = 1.06 if weather.inversion_risk == "high" else (0.94 if weather.inversion_risk == "low" else 1.0)
        blended = (weight * current_pm25 + (1.0 - weight) * cams_val) * stagnation_factor
        return round(max(2.0, blended), 1)

    p1, p6, p24 = _pick(1), _pick(6), _pick(24)
    return MLForecastSummary(
        horizon_1h_pm25=p1,
        horizon_6h_pm25=p6,
        horizon_24h_pm25=p24,
        horizon_1h_category=_pm25_band(p1),
        horizon_6h_category=_pm25_band(p6),
        horizon_24h_category=_pm25_band(p24),
        model_name="anchored_cams_meteorology_baseline",
        forecast_timestamp_ist=now_dt.isoformat(timespec="minutes"),
        data_provenance="Open-Meteo CAMS + ERA5 Reanalysis",
        confidence_note=_FALLBACK_CONFIDENCE_NOTES[reason],
    )


def predict_pm25_horizons(
    city_id: str,
    current_pm25: Optional[float],
    weather: WeatherSnapshot,
    hourly_points: List[HourlyForecastPoint],
) -> MLForecastSummary:
    """Predict +1h, +6h, and +24h PM2.5 using identical causal CAMS/ERA5 preprocessing."""
    now_dt = datetime.now(IST)
    now_str = now_dt.strftime("%Y-%m-%dT%H:00")
    past_points = [p for p in hourly_points if p.timestamp_ist <= now_str and p.pm25 is not None]
    future_points = [p for p in hourly_points if p.timestamp_ist > now_str and p.pm25 is not None]

    model_path = ARTIFACTS_DIR / "pm25_forecaster.joblib"
    path_key = str(model_path)
    if not model_path.exists():
        if path_key not in _MISSING_ARTIFACT_LOGGED_PATHS:
            logger.warning(
                "Outdoor PM2.5 ML fallback activated: city_id=%s reason=artifact_missing artifact=%s",
                city_id,
                model_path.name,
            )
            _MISSING_ARTIFACT_LOGGED_PATHS.add(path_key)
        return _fallback_forecast(
            now_dt=now_dt,
            current_pm25=current_pm25,
            weather=weather,
            future_points=future_points,
            reason="artifact_missing",
        )

    _MISSING_ARTIFACT_LOGGED_PATHS.discard(path_key)

    if len(past_points) < 13:
        logger.warning(
            "Outdoor PM2.5 ML fallback activated: city_id=%s reason=insufficient_history past_points=%d required_points=13 future_points=%d",
            city_id,
            len(past_points),
            len(future_points),
        )
        return _fallback_forecast(
            now_dt=now_dt,
            current_pm25=current_pm25,
            weather=weather,
            future_points=future_points,
            reason="insufficient_history",
        )

    bundle = _load_outdoor_bundle(model_path, city_id=city_id)
    if bundle is None:
        return _fallback_forecast(
            now_dt=now_dt,
            current_pm25=current_pm25,
            weather=weather,
            future_points=future_points,
            reason="artifact_load_failed",
        )

    try:
        # Build inference DataFrame strictly from CAMS hourly timeline (never mixing CPCB station into CAMS lags)
        df_inf = pd.DataFrame([
            {
                "timestamp": p.timestamp_ist,
                "pm25": p.pm25,
                "temperature_2m": p.temperature_c if p.temperature_c is not None else (weather.temperature_c or 25.0),
                "relative_humidity_2m": (
                    p.relative_humidity_pct
                    if p.relative_humidity_pct is not None
                    else (weather.relative_humidity_pct or 58.0)
                ),
                "wind_speed_10m": p.wind_speed_kmh if p.wind_speed_kmh is not None else (weather.wind_speed_kmh or 8.0),
                "surface_pressure": (
                    p.surface_pressure_hpa
                    if p.surface_pressure_hpa is not None
                    else (weather.surface_pressure_hpa or 1012.0)
                ),
                "precipitation": p.precipitation_mm if p.precipitation_mm is not None else (weather.precipitation_mm or 0.0),
            }
            for p in past_points
        ])

        feat_df = build_forecast_features(df_inf, include_targets=False)
        # Backfill 24h lag gracefully only if fewer than 25 historical hours are present
        feat_df["pm25_lag_24h"] = feat_df["pm25_lag_24h"].fillna(feat_df["pm25_roll_mean_24h"])
        feat_df["pm25_delta_24h"] = feat_df["pm25"] - feat_df["pm25_lag_24h"]
        feat_cols = bundle.get("feature_columns", FEATURE_COLUMNS)
        latest_row = feat_df.iloc[-1:]
        X_inf = latest_row[feat_cols].fillna(0.0).to_numpy()
        base_cams_pm = float(latest_row["pm25"].iloc[0])

        horizon_bundles = bundle.get("horizon_bundles")
        preds = {}
        if horizon_bundles:
            for h in (1, 6, 24):
                hb = horizon_bundles[h]
                raw_out = float(hb["model"].predict(X_inf)[0])
                val = (base_cams_pm + raw_out) if hb["target_mode"] == "delta" else raw_out
                preds[h] = max(2.0, round(val, 1))
        else:
            # Backward compatibility with v1 bundles if backup loaded
            for h in (1, 6, 24):
                preds[h] = max(2.0, round(float(bundle["models"][h].predict(X_inf)[0]), 1))

        summary = bundle.get("summary", {})
        h_meta = summary.get("horizons", {})
        h1 = h_meta.get("1h", {})
        algo_1h = h1.get("selected_algorithm", "ML")
        mode_1h = h1.get("target_formulation", "absolute")
        mae_1h = h1.get("test_mae", "--")
        version = bundle.get("version", summary.get("model_version", "2.0.0"))
        provenance = summary.get("dataset_provenance", "Open-Meteo CAMS + ERA5 Reanalysis")

        return MLForecastSummary(
            horizon_1h_pm25=preds[1],
            horizon_6h_pm25=preds[6],
            horizon_24h_pm25=preds[24],
            horizon_1h_category=_pm25_band(preds[1]),
            horizon_6h_category=_pm25_band(preds[6]),
            horizon_24h_category=_pm25_band(preds[24]),
            model_name=f"v{version} {algo_1h} ({mode_1h}, +1h MAE {mae_1h} ug/m3)",
            forecast_timestamp_ist=str(latest_row["timestamp"].iloc[0]),
            data_provenance=provenance,
            validation_summary={
                "version": version,
                "1h_test_mae": mae_1h,
                "1h_loco_mae": summary.get("loco_validation", {}).get("1h", {}).get("mean_mae"),
                "total_rows": summary.get("total_rows"),
            },
            confidence_note=(
                "Trained on multi-year Open-Meteo CAMS + ERA5 archives (2024-2026) with identical causal feature extraction; "
                "predicts modeled background CAMS trajectory."
            ),
        )
    except Exception:
        logger.exception(
            "Outdoor PM2.5 ML fallback activated: city_id=%s reason=inference_failed past_points=%d future_points=%d",
            city_id,
            len(past_points),
            len(future_points),
        )
        return _fallback_forecast(
            now_dt=now_dt,
            current_pm25=current_pm25,
            weather=weather,
            future_points=future_points,
            reason="inference_failed",
        )
