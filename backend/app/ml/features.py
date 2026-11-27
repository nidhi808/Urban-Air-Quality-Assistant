"""Unified zero-leakage feature engineering for outdoor PM2.5 forecasting.

Training (`train_forecaster.py`) and live inference (`predictor.py`) call the
exact same `build_forecast_features` function so there is zero train/serve skew.
All lags, deltas, and rolling statistics use strictly causal observations <= t.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURE_COLUMNS = [
    # Cyclical & seasonal calendar features
    "hour_sin",
    "hour_cos",
    "month_sin",
    "month_cos",
    "day_of_week",
    "is_winter",
    "is_monsoon",
    # Causal PM2.5 autoregressive levels, deltas, and rolling statistics (<= t)
    "pm25",
    "pm25_lag_1h",
    "pm25_lag_3h",
    "pm25_lag_6h",
    "pm25_lag_24h",
    "pm25_delta_1h",
    "pm25_delta_3h",
    "pm25_delta_24h",
    "pm25_roll_mean_6h",
    "pm25_roll_mean_24h",
    "pm25_roll_std_6h",
    # Meteorology & weather-change signals observed up to hour t
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "surface_pressure",
    "precipitation",
    "temp_delta_3h",
    "rh_delta_3h",
    "wind_delta_3h",
    "pressure_delta_6h",
    "stagnation_index",
]


def build_forecast_features(df: pd.DataFrame, include_targets: bool = True) -> pd.DataFrame:
    """Create causal temporal, PM2.5 delta/lag, and weather-derived features from an hourly series.

    Expects a single-city/station DataFrame with columns:
    `timestamp`, `pm25`, `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`,
    and optional `surface_pressure`, `precipitation` (defaulted safely if absent).
    """
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"])
    out = out.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)

    # Guard optional meteorological columns while keeping exact training/inference schema
    if "surface_pressure" not in out.columns:
        out["surface_pressure"] = 1012.0
    else:
        out["surface_pressure"] = out["surface_pressure"].fillna(1012.0)

    if "precipitation" not in out.columns:
        out["precipitation"] = 0.0
    else:
        out["precipitation"] = out["precipitation"].fillna(0.0)

    hour = out["timestamp"].dt.hour.astype(float)
    month = out["timestamp"].dt.month.astype(float)

    out["hour_sin"] = np.sin(2.0 * np.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2.0 * np.pi * hour / 24.0)
    out["month_sin"] = np.sin(2.0 * np.pi * (month - 1.0) / 12.0)
    out["month_cos"] = np.cos(2.0 * np.pi * (month - 1.0) / 12.0)
    out["day_of_week"] = out["timestamp"].dt.dayofweek.astype(float)
    out["is_winter"] = out["timestamp"].dt.month.isin([11, 12, 1, 2]).astype(float)
    out["is_monsoon"] = out["timestamp"].dt.month.isin([6, 7, 8, 9]).astype(float)

    # Strictly causal PM2.5 lags & deltas (no shift(-k) in features)
    out["pm25_lag_1h"] = out["pm25"].shift(1)
    out["pm25_lag_3h"] = out["pm25"].shift(3)
    out["pm25_lag_6h"] = out["pm25"].shift(6)
    out["pm25_lag_24h"] = out["pm25"].shift(24)

    out["pm25_delta_1h"] = out["pm25"] - out["pm25_lag_1h"]
    out["pm25_delta_3h"] = out["pm25"] - out["pm25_lag_3h"]
    out["pm25_delta_24h"] = out["pm25"] - out["pm25_lag_24h"]

    out["pm25_roll_mean_6h"] = out["pm25"].rolling(6, min_periods=3).mean()
    out["pm25_roll_mean_24h"] = out["pm25"].rolling(24, min_periods=12).mean()
    out["pm25_roll_std_6h"] = out["pm25"].rolling(6, min_periods=3).std().fillna(0.0)

    # Weather-derived dynamics (rates of change + humidity/wind stagnation ratio)
    out["temp_delta_3h"] = (out["temperature_2m"] - out["temperature_2m"].shift(3)).fillna(0.0)
    out["rh_delta_3h"] = (out["relative_humidity_2m"] - out["relative_humidity_2m"].shift(3)).fillna(0.0)
    out["wind_delta_3h"] = (out["wind_speed_10m"] - out["wind_speed_10m"].shift(3)).fillna(0.0)
    out["pressure_delta_6h"] = (out["surface_pressure"] - out["surface_pressure"].shift(6)).fillna(0.0)
    out["stagnation_index"] = out["relative_humidity_2m"] / np.maximum(out["wind_speed_10m"], 1.0)

    if include_targets:
        for h in (1, 6, 24):
            out[f"target_pm25_{h}h"] = out["pm25"].shift(-h)
            out[f"target_delta_{h}h"] = out[f"target_pm25_{h}h"] - out["pm25"]

    return out
