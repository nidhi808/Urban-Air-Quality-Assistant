"""Indoor Air Quality Estimator Metadata (Synthetic ML Removed).

Synthetic indoor ML models and fabricated R2/MAE metrics have been removed.
All indoor estimates are computed deterministically via the documented
single-zone ODE mass-balance model in `app.engines.indoor_advisor`.
"""

from __future__ import annotations

import json
from typing import Dict

from app.config import ROOT_DIR


def get_indoor_estimator_metadata() -> Dict[str, object]:
    """Return honest documentation for the transparent physics mass-balance estimator."""
    return {
        "model_family": "Indoor Air Quality — Physics-Based Scenario Estimator",
        "method": "Single-Zone Dynamic Mass-Balance ODE: dC_in/dt = P*lambda*C_out + S/V - (lambda + k)*C_in",
        "is_ml_validated": False,
        "synthetic_metrics_removed": True,
        "calibration_status": (
            "Physics-parameter scenario estimate (air exchange lambda, penetration P, emission S, "
            "and volume V). No synthetic R2/MAE metrics are reported until real indoor IoT sensor datasets are paired."
        ),
        "inputs_classified": {
            "measured": ["Optional ESP32 / indoor PM2.5 sensor (if linked)", "Outdoor station PM2.5"],
            "user_provided": ["Cooking fuel", "Kitchen exhaust", "Incense/coils", "Purifier & CADR", "Window type", "Road proximity"],
            "assumed": ["Room volume V = 120 m3", "Deposition k_dep = 0.40 h^-1", "Literature penetration P & ACH lambda", "Scenario duration = 1.0 h"],
            "estimated": ["Indoor PM2.5 concentration", "Ventilation contribution", "Indoor source share", "Filtration delta", "+/-30% uncertainty range"],
        },
    }


def write_indoor_metadata() -> Dict[str, object]:
    out_dir = ROOT_DIR / "ml_artifacts"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove legacy synthetic indoor ML artifacts if present
    for legacy in ("dalton_indoor_rf.joblib", "dalton_metrics.json"):
        p = out_dir / legacy
        if p.exists():
            p.unlink()
    meta = get_indoor_estimator_metadata()
    (out_dir / "indoor_estimator_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


if __name__ == "__main__":
    print(json.dumps(write_indoor_metadata(), indent=2))
