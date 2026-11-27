"""Scientifically Defensible Pollution-Aware Route Comparison Engine.

Implements the strict evidence hierarchy for route scoring:
A. Actual route geometry + suitable pollution data -> time/distance-weighted concentration
   multiplied by route duration (ug-hr/m3 indicator; never an inhaled dose or clinical risk)
   without unsupported exposure multipliers.
B. Actual route geometry + insufficient pollution data -> returns real route metadata and
   geometry while marking exposure scoring unavailable (`None`).
C. No actual route geometry -> does NOT synthesize road routes, coordinate triangles,
   travel durations, or corridor multipliers; returns an explicit unavailable comparison
   (or a clearly labeled `straight_line_estimate` when origin and destination coordinates
   are supplied).
"""

from __future__ import annotations

import logging
import math
from typing import Dict, List, Optional, Tuple

from app.engines.impact import EMISSION_FACTORS_KG_PER_PKM
from app.schemas import (
    AirQualityOverview,
    ProvidedRouteInput,
    RouteComparison,
    RouteComparisonResponse,
    RouteOptionRequest,
    RoutePollutionSampleInput,
)

logger = logging.getLogger(__name__)

MIN_SAMPLE_COVERAGE_RATIO = 0.5
REQUIRED_ROUTING_CONFIG_NOTE = (
    "No road-network routing provider or local road-graph dataset is configured. "
    "To enable road-network geometry, set ROUTING_PROVIDER (e.g., openrouteservice or osrm) "
    "with OPENROUTESERVICE_API_KEY or OSRM_BASE_URL in the backend environment, and supply "
    "corridor-resolved PM2.5 samples."
)
EXPOSURE_SCIENTIFIC_DISCLOSURE = (
    "Time-weighted PM2.5 x duration (ug-hr/m3) is a concentration-duration indicator only; "
    "it is not an inhaled dose, clinical risk score, or measured personal exposure."
)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle straight-line distance in kilometers between two WGS84 points."""
    r_km = 6371.0088
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _extract_aq_reference(aq: Optional[AirQualityOverview], current_pm25: Optional[float]) -> Dict[str, Optional[object]]:
    if aq is not None:
        raw = aq.pollutants.pm25
        pm_val = float(raw) if raw is not None and math.isfinite(raw) and raw >= 0.0 else None
        source = (
            "ground_station"
            if aq.is_ground_measured
            else ("cams_model" if aq.source_tier.value == "cams_model" else "unavailable")
        )
        if pm_val is None:
            source = "unavailable"
        ts = aq.last_measured_ist or (aq.weather.timestamp_ist if aq.weather else None)
        obs_type = "measured" if aq.is_ground_measured else ("modelled" if pm_val is not None else None)
        return {
            "pm25": pm_val,
            "source": source,
            "timestamp_ist": ts,
            "horizon": "live" if aq.is_ground_measured else ("current_hour" if pm_val is not None else None),
            "observation_type": obs_type,
        }

    if current_pm25 is not None and math.isfinite(current_pm25) and current_pm25 >= 0.0:
        return {
            "pm25": float(current_pm25),
            "source": "background_scalar_input",
            "timestamp_ist": None,
            "horizon": None,
            "observation_type": "estimated",
        }

    return {
        "pm25": None,
        "source": "unavailable",
        "timestamp_ist": None,
        "horizon": None,
        "observation_type": None,
    }


def _score_route_samples(
    cand: ProvidedRouteInput,
    samples: List[RoutePollutionSampleInput],
) -> Dict[str, object]:
    total_count = len(samples)
    valid_samples = [s for s in samples if s.pm25 is not None and math.isfinite(s.pm25) and s.pm25 >= 0.0]
    valid_count = len(valid_samples)
    missing_count = total_count - valid_count

    if total_count == 0 or valid_count == 0:
        return {
            "ok": False,
            "valid_count": valid_count,
            "total_count": total_count,
            "missing_count": missing_count,
            "reason": "All PM2.5 samples along route geometry are missing (`null`).",
        }

    if (valid_count / total_count) < MIN_SAMPLE_COVERAGE_RATIO:
        return {
            "ok": False,
            "valid_count": valid_count,
            "total_count": total_count,
            "missing_count": missing_count,
            "reason": (
                f"Only {valid_count}/{total_count} route PM2.5 samples are valid "
                f"(< {int(MIN_SAMPLE_COVERAGE_RATIO * 100)}% coverage required); missing samples are never zero-filled."
            ),
        }

    # Weight strictly across valid samples (never treating missing samples as 0)
    if all(s.duration_minutes is not None and s.duration_minutes > 0 for s in valid_samples):
        weights = [float(s.duration_minutes) for s in valid_samples]
        weight_basis = "time_weighted"
    elif all(s.distance_km is not None for s in valid_samples) and sum(float(s.distance_km) for s in valid_samples) > 0:
        weights = [float(s.distance_km) for s in valid_samples]
        weight_basis = "distance_weighted"
    else:
        weights = [1.0 for _ in valid_samples]
        weight_basis = "uniform_segment_mean"

    total_weight = sum(weights)
    if total_weight <= 0:
        return {
            "ok": False,
            "valid_count": valid_count,
            "total_count": total_count,
            "missing_count": missing_count,
            "reason": "Route sample weights sum to zero; cannot compute weighted concentration.",
        }

    avg_pm25 = sum(float(s.pm25) * w for s, w in zip(valid_samples, weights)) / total_weight
    obs_types = {s.observation_type for s in valid_samples}
    if missing_count == 0 and obs_types == {"measured"}:
        exp_status = "measured"
    elif missing_count == 0 and obs_types <= {"modelled", "forecast"}:
        exp_status = "modelled"
    else:
        exp_status = "estimated"

    sources = sorted({s.source for s in valid_samples if s.source})
    timestamps = [s.timestamp_ist for s in valid_samples if s.timestamp_ist]
    horizons = sorted({s.forecast_horizon for s in valid_samples if s.forecast_horizon})

    return {
        "ok": True,
        "avg_pm25": round(avg_pm25, 1),
        "raw_avg_pm25": avg_pm25,
        "exposure_score": round(avg_pm25 * (cand.duration_minutes / 60.0), 1),
        "raw_exposure_score": avg_pm25 * (cand.duration_minutes / 60.0),
        "exposure_status": exp_status,
        "method": f"{weight_basis}_pm25_x_duration_hours",
        "pollution_source": ", ".join(sources) if sources else "route_segment_samples",
        "timestamp_ist": timestamps[0] if timestamps else None,
        "horizon": ", ".join(horizons) if horizons else None,
        "valid_count": valid_count,
        "total_count": total_count,
        "missing_count": missing_count,
    }


def evaluate_route_comparison(
    req: RouteOptionRequest,
    aq: Optional[AirQualityOverview] = None,
    current_pm25: Optional[float] = None,
) -> RouteComparisonResponse:
    """Evaluate route options strictly following the geometry + pollution data hierarchy."""
    aq_ref = _extract_aq_reference(aq, current_pm25)
    ref_pm25: Optional[float] = aq_ref["pm25"]  # type: ignore[assignment]

    # Branch C: No actual route geometry provided / configured
    if not req.candidate_routes:
        has_od_pair = (
            req.origin_lat is not None
            and req.origin_lon is not None
            and req.destination_lat is not None
            and req.destination_lon is not None
        )
        if has_od_pair:
            sl_km = round(
                _haversine_km(
                    float(req.origin_lat),
                    float(req.origin_lon),
                    float(req.destination_lat),
                    float(req.destination_lon),
                ),
                2,
            )
            dist_source = "straight_line_estimate"
            route_name = f"Direct-Line Estimate ({req.origin_label} to {req.destination_label})"
            explanation = (
                f"Great-circle straight-line distance ({sl_km} km) is shown for reference only. "
                "Road distance, travel duration, and corridor pollution exposure cannot be scored "
                "without an active road-network routing provider."
            )
        else:
            sl_km = round(float(req.distance_km), 2) if req.distance_km is not None else None
            dist_source = "user_input_only" if req.distance_km is not None else "unavailable"
            route_name = "Route Comparison Unavailable (No Road Geometry)"
            explanation = (
                "No road-network routing provider or corridor geometry is configured; "
                "synthetic route alternatives and multipliers are disabled."
            )

        limitations = [
            "No road-network routing geometry is available (synthetic triangle corridors removed).",
            "Travel duration and route-level pollution exposure require actual road geometry and corridor PM2.5 samples.",
        ]
        if ref_pm25 is None:
            limitations.append("Background PM2.5 at the reference location is also unavailable.")
        else:
            limitations.append(
                f"Only a single background PM2.5 reading ({round(ref_pm25, 1)} ug/m3, {aq_ref['source']}) "
                "exists for this area; it cannot differentiate street corridors."
            )

        placeholder = RouteComparison(
            route_name=route_name,
            transport_mode=None,
            duration_minutes=None,
            distance_km=sl_km,
            avg_segment_pm25=None,
            relative_exposure_score=None,
            weighted_route_score=None,
            estimated_co2e_kg=None,
            explanation=explanation,
            geometry_available=False,
            geometry_source="none",
            geometry_coordinates=None,
            distance_source=dist_source,
            travel_time_source="unavailable",
            pollution_source=str(aq_ref["source"]),
            pollution_timestamp_ist=aq_ref["timestamp_ist"],  # type: ignore[arg-type]
            pollution_horizon=aq_ref["horizon"],  # type: ignore[arg-type]
            exposure_method="none",
            exposure_status="unavailable",
            comparison_supported=False,
            is_recommended=False,
            limitations=limitations,
        )

        return RouteComparisonResponse(
            comparison_supported=False,
            status="unavailable",
            mode=req.mode,
            geometry_available=False,
            geometry_source="none",
            distance_source=dist_source,
            travel_time_source="unavailable",
            pollution_source=str(aq_ref["source"]),
            pollution_timestamp_ist=aq_ref["timestamp_ist"],  # type: ignore[arg-type]
            pollution_horizon=aq_ref["horizon"],  # type: ignore[arg-type]
            reference_background_pm25=round(ref_pm25, 1) if ref_pm25 is not None else None,
            exposure_method="none (road geometry unavailable)",
            exposure_status="unavailable",
            recommended_route_name=None,
            required_configuration=REQUIRED_ROUTING_CONFIG_NOTE,
            limitations=limitations,
            disclosure=EXPOSURE_SCIENTIFIC_DISCLOSURE,
            routes=[placeholder],
        )

    # Branch A / B: Actual route geometry supplied by routing provider / dataset
    weights = {
        "fastest": (1.0, 0.0),
        "lower_exposure": (0.2, 0.8),
        "balanced": (0.5, 0.5),
    }
    alpha, beta = weights[req.mode]

    evaluated: List[Tuple[ProvidedRouteInput, Dict[str, object], Optional[float]]] = []
    for cand in req.candidate_routes:
        if cand.pollution_samples is not None:
            scored = _score_route_samples(cand, cand.pollution_samples)
        elif ref_pm25 is not None:
            # Single background point only -> uniform background concentration without fake multipliers
            raw_exp = ref_pm25 * (cand.duration_minutes / 60.0)
            scored = {
                "ok": True,
                "avg_pm25": round(ref_pm25, 1),
                "raw_avg_pm25": ref_pm25,
                "exposure_score": round(raw_exp, 1),
                "raw_exposure_score": raw_exp,
                "exposure_status": aq_ref["observation_type"] or "estimated",
                "method": "uniform_background_pm25_x_duration_hours",
                "pollution_source": str(aq_ref["source"]),
                "timestamp_ist": aq_ref["timestamp_ist"],
                "horizon": aq_ref["horizon"],
                "valid_count": 1,
                "total_count": 1,
                "missing_count": 0,
                "single_point_only": True,
            }
        else:
            scored = {
                "ok": False,
                "valid_count": 0,
                "total_count": 0,
                "missing_count": 0,
                "reason": "Missing PM2.5 data along route geometry and no background concentration available.",
            }

        ef = EMISSION_FACTORS_KG_PER_PKM.get(cand.transport_mode)
        co2e = round(ef * cand.distance_km, 2) if ef is not None else None
        evaluated.append((cand, scored, co2e))

    comparable_items = [(cand, sc) for cand, sc, _ in evaluated if sc["ok"]]
    # Require >= 2 comparable routes (with non-zero maxes) to claim a cross-route weighted comparison
    comparison_supported = len(comparable_items) >= 2 or (req.mode == "fastest" and len(evaluated) >= 2)
    if req.mode != "fastest":
        comparison_supported = len(comparable_items) >= 2

    max_dur = max((c.duration_minutes for c, _, _ in evaluated), default=0.0)
    max_exp = max((float(sc["raw_exposure_score"]) for _, sc in comparable_items), default=0.0)

    route_results: List[RouteComparison] = []
    for cand, sc, co2e in evaluated:
        route_lims: List[str] = []
        if not sc["ok"]:
            route_lims.append(str(sc["reason"]))
        elif sc.get("missing_count", 0) > 0:
            route_lims.append(
                f"{sc['missing_count']} of {sc['total_count']} pollution samples were missing (`null`) "
                "and excluded without zero-imputation."
            )
        if sc.get("single_point_only"):
            route_lims.append(
                "Only single-point background PM2.5 is available; spatial street-corridor differences are unresolved."
            )

        w_score: Optional[float] = None
        if comparison_supported:
            if req.mode == "fastest" and max_dur > 0:
                w_score = round(cand.duration_minutes / max_dur, 3)
            elif sc["ok"] and max_dur > 0 and max_exp > 0:
                w_score = round(
                    alpha * (cand.duration_minutes / max_dur)
                    + beta * (float(sc["raw_exposure_score"]) / max_exp),
                    3,
                )
            elif sc["ok"] and max_dur > 0 and max_exp == 0.0:
                # All valid PM2.5 samples are exact 0.0 -> exposure term is 0.0
                w_score = round(alpha * (cand.duration_minutes / max_dur), 3)

        route_results.append(
            RouteComparison(
                route_name=cand.route_name,
                transport_mode=cand.transport_mode,
                duration_minutes=round(cand.duration_minutes, 1),
                distance_km=round(cand.distance_km, 2),
                avg_segment_pm25=sc["avg_pm25"] if sc["ok"] else None,  # type: ignore[arg-type]
                relative_exposure_score=sc["exposure_score"] if sc["ok"] else None,  # type: ignore[arg-type]
                weighted_route_score=w_score,
                estimated_co2e_kg=co2e,
                explanation=(
                    f"Road route via {cand.geometry_source} ({cand.distance_km:.2f} km, {cand.duration_minutes:.1f} min). "
                    + (
                        f"Concentration-duration indicator: {sc['exposure_score']} ug-hr/m3 using {sc['method']}."
                        if sc["ok"]
                        else f"Exposure scoring unavailable: {sc['reason']}"
                    )
                ),
                geometry_available=True,
                geometry_source=cand.geometry_source,
                geometry_coordinates=list(cand.geometry_coordinates),
                distance_source=cand.distance_source,
                travel_time_source=cand.travel_time_source,
                pollution_source=str(sc.get("pollution_source") or aq_ref["source"]),
                pollution_timestamp_ist=sc.get("timestamp_ist"),  # type: ignore[arg-type]
                pollution_horizon=sc.get("horizon"),  # type: ignore[arg-type]
                exposure_method=str(sc.get("method") or "none"),
                exposure_status=str(sc.get("exposure_status") or "unavailable"),  # type: ignore[arg-type]
                comparison_supported=comparison_supported and bool(sc["ok"] or req.mode == "fastest"),
                is_recommended=False,
                valid_sample_count=int(sc["valid_count"]) if "valid_count" in sc else None,
                total_sample_count=int(sc["total_count"]) if "total_count" in sc else None,
                missing_sample_count=int(sc["missing_count"]) if "missing_count" in sc else None,
                limitations=route_lims,
            )
        )

    recommended_name: Optional[str] = None
    if comparison_supported:
        scored_routes = [r for r in route_results if r.weighted_route_score is not None]
        if len(scored_routes) >= 2:
            route_results.sort(
                key=lambda r: (
                    r.weighted_route_score is None,
                    r.weighted_route_score if r.weighted_route_score is not None else float("inf"),
                )
            )
            route_results[0].is_recommended = True
            recommended_name = route_results[0].route_name

    # Aggregate top-level metadata honestly
    top_limitations: List[str] = []
    for r in route_results:
        for lim in r.limitations:
            if lim not in top_limitations:
                top_limitations.append(lim)

    if len(comparable_items) == len(evaluated) and len(comparable_items) > 0:
        overall_status = "supported"
    elif len(comparable_items) > 0:
        overall_status = "partial"
    else:
        overall_status = "unavailable"

    first_valid = comparable_items[0][1] if comparable_items else None
    top_poll_src = str(first_valid["pollution_source"]) if first_valid else str(aq_ref["source"])
    top_ts = first_valid.get("timestamp_ist") if first_valid else aq_ref["timestamp_ist"]
    top_horizon = first_valid.get("horizon") if first_valid else aq_ref["horizon"]
    top_method = str(first_valid["method"]) if first_valid else "none"
    top_exp_status = str(first_valid["exposure_status"]) if first_valid else "unavailable"

    return RouteComparisonResponse(
        comparison_supported=comparison_supported and overall_status != "unavailable",
        status=overall_status,  # type: ignore[arg-type]
        mode=req.mode,
        geometry_available=True,
        geometry_source=", ".join(sorted({c.geometry_source for c, _, _ in evaluated})),
        distance_source=", ".join(sorted({c.distance_source for c, _, _ in evaluated})),
        travel_time_source=", ".join(sorted({c.travel_time_source for c, _, _ in evaluated})),
        pollution_source=top_poll_src,
        pollution_timestamp_ist=top_ts,  # type: ignore[arg-type]
        pollution_horizon=top_horizon,  # type: ignore[arg-type]
        reference_background_pm25=round(ref_pm25, 1) if ref_pm25 is not None else None,
        exposure_method=top_method,
        exposure_status=top_exp_status,  # type: ignore[arg-type]
        recommended_route_name=recommended_name,
        required_configuration=None,
        limitations=top_limitations,
        disclosure=EXPOSURE_SCIENTIFIC_DISCLOSURE,
        routes=route_results,
    )


def evaluate_routes(
    req: RouteOptionRequest,
    current_pm25: Optional[float] = None,
    aq: Optional[AirQualityOverview] = None,
) -> List[RouteComparison]:
    """Return evaluated RouteComparison list preserving caller compatibility."""
    return evaluate_route_comparison(req, aq=aq, current_pm25=current_pm25).routes
