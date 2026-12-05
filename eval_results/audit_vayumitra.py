"""Measure exact VayuMitra chronological split date ranges and MAE reductions."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import CITIES  # noqa: E402
from app.ml.features import FEATURE_COLUMNS, build_forecast_features  # noqa: E402


def main() -> None:
    metrics_path = REPO_ROOT / "ml_artifacts" / "forecaster_metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))

    # Exact MAE percentage reduction: (persistence - model) / persistence * 100
    reductions = {}
    for h in ("1h", "6h", "24h"):
        hd = metrics["horizons"][h]
        p_mae = hd["persistence_mae"]
        m_mae = hd["test_mae"]
        pct = (p_mae - m_mae) / p_mae * 100.0
        reductions[h] = {
            "persistence_mae": p_mae,
            "model_mae": m_mae,
            "pct_reduction_exact": pct,
            "pct_reduction_2dp": round(pct, 2),
        }

    # Reproduce exact chronological split date ranges from train_forecaster.py
    csv_path = REPO_ROOT / "data" / "processed" / "outdoor_7cities_multiyear_hourly.csv"
    cached_all = pd.read_csv(csv_path)
    city_map = {cid: grp.copy() for cid, grp in cached_all.groupby("city_id")}

    featured_frames = []
    for cid in CITIES:
        feat_df = build_forecast_features(city_map[cid], include_targets=True)
        req_cols = FEATURE_COLUMNS + [f"target_pm25_{h}h" for h in (1, 6, 24)]
        feat_clean = feat_df.dropna(subset=req_cols).copy()
        feat_clean["city_id"] = cid
        featured_frames.append(feat_clean)

    full_df = pd.concat(featured_frames, ignore_index=True).sort_values("timestamp").reset_index(drop=True)
    n = len(full_df)
    train_end = int(n * 0.70)
    val_end = int(n * 0.85)

    train_df = full_df.iloc[:train_end]
    val_df = full_df.iloc[train_end:val_end]
    test_df = full_df.iloc[val_end:]

    out = {
        "total_usable_rows_measured": n,
        "split_counts_measured": {
            "train": len(train_df),
            "val": len(val_df),
            "test": len(test_df),
        },
        "split_date_ranges_measured": {
            "train": {"start": str(train_df["timestamp"].iloc[0]), "end": str(train_df["timestamp"].iloc[-1])},
            "val": {"start": str(val_df["timestamp"].iloc[0]), "end": str(val_df["timestamp"].iloc[-1])},
            "test": {"start": str(test_df["timestamp"].iloc[0]), "end": str(test_df["timestamp"].iloc[-1])},
        },
        "mae_reduction_pct": reductions,
        "feature_count": len(FEATURE_COLUMNS),
        "city_count": len(CITIES),
    }

    out_path = Path(__file__).resolve().parent / "vayumitra_audit.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
