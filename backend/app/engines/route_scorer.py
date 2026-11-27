"""Pollution-Aware Journey & Route Exposure Scorer.

Implements E_route = sum(C_i * t_i) and weighted objective R = alpha * T_norm + beta * E_norm.
"""

from __future__ import annotations

from typing import List

from app.engines.impact import EMISSION_FACTORS_KG_PER_PKM
from app.schemas import RouteComparison, RouteOptionRequest


def evaluate_routes(req: RouteOptionRequest, current_pm25: float) -> List[RouteComparison]:
    """Compare 3 urban route alternatives using exposure + travel time scoring."""
    weights = {
        "fastest": (1.0, 0.0),
        "lower_exposure": (0.2, 0.8),
        "balanced": (0.5, 0.5),
    }
    alpha, beta = weights.get(req.mode, (0.5, 0.5))

    # Candidate route profiles grounded in multimodal urban transport research
    raw_candidates = [
        {
            "name": "Route A — Main Arterial Highway (Shortest Distance)",
            "mode": "petrol_car",
            "duration_min": round(req.distance_km * 3.1, 1),
            "distance_km": round(req.distance_km, 1),
            "pm25": round(current_pm25 * 1.28, 1),  # Roadside traffic corridor elevation
            "explanation": "Shortest road distance, but follows congested arterial traffic with ~25–30% higher roadside PM2.5/NO2.",
        },
        {
            "name": "Route B — Secondary Residential & Tree-Lined Corridor",
            "mode": "bus",
            "duration_min": round(req.distance_km * 3.7, 1),
            "distance_km": round(req.distance_km * 1.12, 1),
            "pm25": round(current_pm25 * 0.86, 1),
            "explanation": "Slightly longer distance away from heavy diesel corridors, lowering estimated roadside inhalation exposure.",
        },
        {
            "name": "Route C — Metro / Rail Corridor + Last-Mile Walk",
            "mode": "metro",
            "duration_min": round(req.distance_km * 2.9 + 8.0, 1),
            "distance_km": round(req.distance_km * 1.05, 1),
            "pm25": round(current_pm25 * 0.62, 1),
            "explanation": "Combines enclosed transit and low-emission travel, reducing both personal PM2.5 exposure and per-trip CO2e.",
        },
    ]

    exposures = [c["pm25"] * (c["duration_min"] / 60.0) for c in raw_candidates]
    durations = [c["duration_min"] for c in raw_candidates]
    max_exp = max(exposures) or 1.0
    max_dur = max(durations) or 1.0

    results: List[RouteComparison] = []
    for cand, exp in zip(raw_candidates, exposures):
        score = alpha * (cand["duration_min"] / max_dur) + beta * (exp / max_exp)
        ef = EMISSION_FACTORS_KG_PER_PKM.get(cand["mode"], 0.171)
        results.append(
            RouteComparison(
                route_name=cand["name"],
                transport_mode=cand["mode"],
                duration_minutes=cand["duration_min"],
                distance_km=cand["distance_km"],
                avg_segment_pm25=cand["pm25"],
                relative_exposure_score=round(exp, 1),
                weighted_route_score=round(score, 3),
                estimated_co2e_kg=round(ef * cand["distance_km"], 2),
                explanation=cand["explanation"],
            )
        )

    results.sort(key=lambda r: r.weighted_route_score)
    return results
