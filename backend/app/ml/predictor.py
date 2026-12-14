"""PM2.5 forecasting inference wrapper (+1h, +6h, +24h).

Loads trained ML artifacts (`ml_artifacts/pm25_forecaster.joblib`) and executes
the EXACT same `build_forecast_features` pipeline used during training — strictly
on causal CAMS/ERA5 timeline observations so train/serve distributions never mix.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from app.config import ROOT_DIR
from app.data_providers.validator import IST, parse_timestamp_ist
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


def _valid_pm25(value: Optional[float]) -> Optional[float]:
    """Return finite non-negative PM2.5 as float, or None if missing/invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < 0.0:
        return None
    return num


def _parse_ist_timestamp(raw_ts: Optional[str]) -> Optional[datetime]:
    """Normalize ISO timestamps (naive assumed IST, aware converted to IST)."""
    dt = parse_timestamp_ist(raw_ts)
    if dt is None:
        return None
    return dt.astimezone(IST).replace(second=0, microsecond=0)


def _fallback_forecast(
    now_dt: datetime,
    anchor_hour: datetime,
    current_pm25: Optional[float],
    current_source_tier: Optional[str],
    weather: WeatherSnapshot,
    future_points_with_ts: List[Tuple[datetime, HourlyForecastPoint]],
    reason: str,
    cams_current_pm25: Optional[float] = None,
) -> MLForecastSummary:
    valid_current = _valid_pm25(current_pm25)
    same_cams_regime = current_source_tier == "cams_model"

    # Build deterministic timestamp-indexed map of valid future CAMS PM2.5 values
    future_by_ts: Dict[datetime, float] = {}
    duplicate_timestamps = 0
    for dt_ist, point in future_points_with_ts:
        if dt_ist in future_by_ts:
            duplicate_timestamps += 1
            continue
        pm_valid = _valid_pm25(point.pm25)
        if pm_valid is not None:
            future_by_ts[dt_ist] = pm_valid

    if duplicate_timestamps:
        logger.warning(
            "Duplicate future forecast timestamps encountered during fallback (%d duplicates ignored); anchor=%s",
            duplicate_timestamps,
            anchor_hour.isoformat(),
        )

    stagnation_factor = (
        1.06
        if weather.inversion_risk == "high"
        else (0.94 if weather.inversion_risk == "low" else 1.0)
    )
    blending_applied = False
    preds: Dict[int, Optional[float]] = {}
    target_timestamps_ist: Dict[str, str] = {}
    available_horizons: List[int] = []
    unavailable_horizons: List[int] = []

    for h in (1, 6, 24):
        target_dt = anchor_hour + timedelta(hours=h)
        target_timestamps_ist[f"{h}h"] = target_dt.isoformat(timespec="minutes")
        cams_val = future_by_ts.get(target_dt)
        if cams_val is None:
            preds[h] = None
            unavailable_horizons.append(h)
            continue

        if same_cams_regime and valid_current is not None:
            weight = {1: 0.72, 6: 0.40, 24: 0.15}[h]
            raw_val = (weight * valid_current + (1.0 - weight) * cams_val) * stagnation_factor
            blending_applied = True
        else:
            raw_val = cams_val

        if not math.isfinite(raw_val) or raw_val < 0.0:
            preds[h] = None
            unavailable_horizons.append(h)
            continue

        preds[h] = round(raw_val, 1)
        available_horizons.append(h)

    if current_source_tier == "cams_model":
        if valid_current is not None and blending_applied:
            provenance_note = " Anchored CAMS-to-CAMS grid trajectory."
        else:
            provenance_note = " Unblended Open-Meteo CAMS grid trajectory (current CAMS reading unavailable)."
        data_provenance = "Open-Meteo CAMS + ERA5 Reanalysis"
    elif current_source_tier == "ground_station":
        provenance_note = (
            " Unblended Open-Meteo CAMS grid trajectory "
            "(physical ground-station PM2.5 is not blended with CAMS grid estimates)."
        )
        data_provenance = "Open-Meteo CAMS Grid Forecast (unblended with ground station)"
    else:
        provenance_note = (
            " Unblended Open-Meteo CAMS grid trajectory "
            "(current observation source provenance unavailable; no blending applied)."
        )
        data_provenance = "Open-Meteo CAMS Grid Forecast (source provenance unavailable)"

    if unavailable_horizons:
        missing_txt = ", ".join(f"+{h}h" for h in unavailable_horizons)
        horizon_note = f" Unavailable horizon(s) due to missing/invalid target timestamp: {missing_txt}."
    else:
        horizon_note = ""

    return MLForecastSummary(
        horizon_1h_pm25=preds[1],
        horizon_6h_pm25=preds[6],
        horizon_24h_pm25=preds[24],
        horizon_1h_category=_pm25_band(preds[1]),
        horizon_6h_category=_pm25_band(preds[6]),
        horizon_24h_category=_pm25_band(preds[24]),
        cams_current_pm25=round(cams_current_pm25, 1) if cams_current_pm25 is not None else None,
        model_name="anchored_cams_meteorology_baseline",
        forecast_timestamp_ist=anchor_hour.isoformat(timespec="minutes"),
        data_provenance=data_provenance,
        validation_summary={
            "mode": "fallback",
            "fallback_reason": reason,
            "current_source_tier": current_source_tier or "unknown",
            "blending_applied": blending_applied,
            "issuance_hour_ist": anchor_hour.isoformat(timespec="minutes"),
            "target_timestamps_ist": target_timestamps_ist,
            "available_horizons": available_horizons,
            "unavailable_horizons": unavailable_horizons,
        },
        confidence_note=f"{_FALLBACK_CONFIDENCE_NOTES[reason]}{provenance_note}{horizon_note}",
    )


def predict_pm25_horizons(
    city_id: str,
    current_pm25: Optional[float],
    weather: WeatherSnapshot,
    hourly_points: List[HourlyForecastPoint],
    current_source_tier: Optional[str] = None,
    reference_time: Optional[datetime] = None,
) -> MLForecastSummary:
    """Predict +1h, +6h, and +24h PM2.5 using identical causal CAMS/ERA5 preprocessing."""
    if reference_time is not None:
        now_dt = reference_time.replace(tzinfo=IST) if reference_time.tzinfo is None else reference_time.astimezone(IST)
    else:
        now_dt = datetime.now(IST)
    anchor_hour = now_dt.replace(minute=0, second=0, microsecond=0)

    parsed_points: List[Tuple[datetime, HourlyForecastPoint]] = []
    for p in hourly_points:
        dt_ist = _parse_ist_timestamp(p.timestamp_ist)
        if dt_ist is not None:
            parsed_points.append((dt_ist, p))
    parsed_points.sort(key=lambda item: item[0])

    past_points: List[HourlyForecastPoint] = []
    past_seen: set[datetime] = set()
    future_points_with_ts: List[Tuple[datetime, HourlyForecastPoint]] = []
    for dt_ist, p in parsed_points:
        if dt_ist <= anchor_hour:
            if _valid_pm25(p.pm25) is not None and dt_ist not in past_seen:
                past_seen.add(dt_ist)
                past_points.append(p)
        else:
            future_points_with_ts.append((dt_ist, p))

    latest_past_cams = _valid_pm25(past_points[-1].pm25) if past_points else None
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
            anchor_hour=anchor_hour,
            current_pm25=current_pm25,
            current_source_tier=current_source_tier,
            weather=weather,
            future_points_with_ts=future_points_with_ts,
            reason="artifact_missing",
            cams_current_pm25=latest_past_cams,
        )

    _MISSING_ARTIFACT_LOGGED_PATHS.discard(path_key)

    if len(past_points) < 13:
        logger.warning(
            "Outdoor PM2.5 ML fallback activated: city_id=%s reason=insufficient_history past_points=%d required_points=13 future_points=%d",
            city_id,
            len(past_points),
            len(future_points_with_ts),
        )
        return _fallback_forecast(
            now_dt=now_dt,
            anchor_hour=anchor_hour,
            current_pm25=current_pm25,
            current_source_tier=current_source_tier,
            weather=weather,
            future_points_with_ts=future_points_with_ts,
            reason="insufficient_history",
            cams_current_pm25=latest_past_cams,
        )

    bundle = _load_outdoor_bundle(model_path, city_id=city_id)
    if bundle is None:
        return _fallback_forecast(
            now_dt=now_dt,
            anchor_hour=anchor_hour,
            current_pm25=current_pm25,
            current_source_tier=current_source_tier,
            weather=weather,
            future_points_with_ts=future_points_with_ts,
            reason="artifact_load_failed",
            cams_current_pm25=latest_past_cams,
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
            cams_current_pm25=round(base_cams_pm, 1),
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
            len(future_points_with_ts),
        )
        return _fallback_forecast(
            now_dt=now_dt,
            anchor_hour=anchor_hour,
            current_pm25=current_pm25,
            current_source_tier=current_source_tier,
            weather=weather,
            future_points_with_ts=future_points_with_ts,
            reason="inference_failed",
            cams_current_pm25=latest_past_cams,
        )
