"""Deterministic Personal Relative Exposure Estimator.

Computes E_rel = sum(C_i * t_i * activity_factor_i * (1 - mask_efficiency_i)).
Explicitly labeled as a relative exposure-risk indicator, not clinical dose.
"""

from __future__ import annotations

from typing import Dict, List

from app.schemas import ExposureSlot

ACTIVITY_FACTORS: Dict[str, float] = {
    "rest": 1.0,
    "light": 1.35,
    "moderate": 1.75,
    "vigorous": 2.8,
}

MASK_EFFICIENCY: Dict[str, float] = {
    "none": 0.0,
    "surgical": 0.35,
    "n95": 0.85,
}

COMMUTE_EXPOSURE_MULTIPLIER: Dict[str, float] = {
    "none": 0.65,
    "car": 0.85,
    "metro": 0.65,
    "train": 0.80,
    "bus": 1.05,
    "two_wheeler": 1.35,
    "walk": 1.25,
}


def compute_slot_exposure(
    pm25: float,
    duration_hours: float,
    activity_intensity: str = "rest",
    mask_type: str = "none",
    env_multiplier: float = 1.0,
) -> float:
    f_act = ACTIVITY_FACTORS.get(activity_intensity, 1.0)
    eta = MASK_EFFICIENCY.get(mask_type, 0.0)
    return round(max(0.0, pm25 * env_multiplier * duration_hours * f_act * (1.0 - eta)), 1)


def sum_exposure(slots: List[ExposureSlot]) -> float:
    return round(sum(s.relative_exposure for s in slots), 1)
