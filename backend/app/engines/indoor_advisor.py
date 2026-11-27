"""Transparent Physics Mass-Balance Indoor Air Quality Scenario Estimator.

Implements the exact single-zone well-mixed ODE under constant-input assumptions
for C_out, lambda, P, S, V, k_dep, and rated CADR over scenario duration t:

    dC_in/dt = P * lambda * C_out + (S / V) - (lambda + k_dep + k_filter) * C_in

Analytical solution (L = lambda + k_dep + k_filter):
    C_in(t) = C_in(0) * e^(-L*t)
              + [(P * lambda * C_out) / L] * (-expm1(-L*t))
              + [(S / V) / L] * (-expm1(-L*t))

Key modeling & reporting invariants:
- `purifier_cadr_m3h` represents manufacturer-rated Clean Air Delivery Rate
  (m3/h, already incorporating single-pass filtration efficiency), so
  k_filter = CADR / V with no redundant efficiency multiplier.
- Current sensor readings (`measured_indoor_pm25_ug_m3`) are kept strictly
  separate from modeled future concentrations (`predicted_indoor_pm25_ug_m3`).
- Contribution breakdown terms always sum to the modeled ODE prediction at time t.
- No universal instrument tolerance (such as +/-10%) is claimed unless explicit
  sensor calibration/specification metadata supports it.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from app.schemas import (
    BudgetTier,
    HourlyForecastPoint,
    HouseholdProfile,
    IndoorAssessment,
)

# Physical defaults (explicitly disclosed scenario assumptions)
DEFAULT_ROOM_VOLUME_M3 = 120.0  # ~40 m2 living space x 3 m ceiling height
NATURAL_DEPOSITION_RATE_H = 0.40  # PM2.5 natural deposition loss rate (h^-1)
DEFAULT_ASSUMED_RATED_CADR_M3H = 250.0  # Typical residential HEPA rated CADR (m3/h)


def _validate_finite_non_negative(name: str, value: float, allow_zero: bool = True) -> float:
    """Reject NaN, infinity, and out-of-domain negative inputs cleanly."""
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite (got {value}).")
    if allow_zero:
        if v < 0.0:
            raise ValueError(f"{name} must be >= 0 (got {value}).")
    else:
        if v <= 0.0:
            raise ValueError(f"{name} must be > 0 (got {value}).")
    return v


def _indoor_risk_band(pm25: float) -> str:
    if pm25 <= 25:
        return "Low"
    if pm25 <= 50:
        return "Moderate"
    if pm25 <= 90:
        return "Elevated"
    return "High"


def _ventilation_and_penetration(profile: HouseholdProfile, c_out: float) -> Tuple[float, float]:
    """Return air exchange rate lambda (h^-1) and dimensionless penetration factor P."""
    if profile.window_type == "sealed_ac":
        ach = 0.35
        penetration = 0.62
    elif profile.window_type == "limited":
        ach = 0.65
        penetration = 0.74
    else:
        ach = 1.45 if c_out < 90.0 else 0.90
        penetration = 0.84

    road_ach_adj = {"quiet_residential": -0.05, "moderate_street": 0.0, "main_road": 0.15}.get(
        profile.road_proximity, 0.0
    )
    road_p_adj = {"quiet_residential": -0.04, "moderate_street": 0.0, "main_road": 0.05}.get(
        profile.road_proximity, 0.0
    )
    return max(0.0, ach + road_ach_adj), max(0.0, min(1.0, penetration + road_p_adj))


def _indoor_emission_rate_ug_h(profile: HouseholdProfile) -> Tuple[float, float, float]:
    """Return (S_cooking_ug_h, S_incense_ug_h, S_baseline_ug_h) mass emission rates (ug/h)."""
    cook_ug_h = {
        "electric_induction": 450.0,
        "lpg": 2600.0,
        "mixed": 4200.0,
        "biomass": 11000.0,
    }.get(profile.cooking_fuel, 2600.0)
    if profile.has_kitchen_exhaust:
        cook_ug_h *= 0.42  # externally vented kitchen hood captures ~58% of plume

    incense_ug_h = 3200.0 if profile.burns_incense_or_coils else 0.0
    baseline_ug_h = 350.0  # baseline resuspension & household occupancy
    return cook_ug_h, incense_ug_h, baseline_ug_h


def _solve_analytical_ode(
    c_init: float,
    c_out: float,
    ach: float,
    penetration: float,
    source_term_rate: float,
    k_dep: float,
    k_filt: float,
    duration_hours: float,
) -> Tuple[float, float, float, float, float]:
    """Exact analytical ODE solution separating all three terms in ug/m3.

    Uses the exact zero-loss limit strictly when total_loss == 0.0, and uses
    -math.expm1(-L * t) for every positive total_loss > 0.0.
    """
    t = _validate_finite_non_negative("duration_hours", duration_hours)
    total_loss = ach + k_dep + k_filt  # L (h^-1)
    infil_rate = penetration * ach * c_out  # ug / (m3 * h)

    if total_loss == 0.0:
        # Exact zero-loss limit (lambda = k_dep = k_filter = 0)
        c_init_contrib = c_init
        c_out_contrib = infil_rate * t
        c_src_contrib = source_term_rate * t
        c_end = c_init_contrib + c_out_contrib + c_src_contrib
        c_ss = c_end if (infil_rate + source_term_rate) == 0.0 else float("inf")
        return c_end, c_init_contrib, c_out_contrib, c_src_contrib, c_ss

    lt = total_loss * t
    decay = math.exp(-lt)
    one_minus_decay = -math.expm1(-lt)

    c_init_contrib = c_init * decay
    c_out_contrib = (infil_rate / total_loss) * one_minus_decay
    c_src_contrib = (source_term_rate / total_loss) * one_minus_decay
    c_end = c_init_contrib + c_out_contrib + c_src_contrib
    c_ss = (infil_rate + source_term_rate) / total_loss
    return c_end, c_init_contrib, c_out_contrib, c_src_contrib, c_ss


def solve_mass_balance_scenario(
    outdoor_pm25: Optional[float],
    profile: HouseholdProfile,
    duration_hours: float = 1.0,
    measured_indoor_pm25: Optional[float] = None,
    *,
    sensor_tolerance_pct: Optional[float] = None,
    initial_indoor_pm25: Optional[float] = None,
    air_exchange_rate_h: Optional[float] = None,
    penetration_factor: Optional[float] = None,
    emission_rate_ug_h: Optional[float] = None,
    room_volume_m3: float = DEFAULT_ROOM_VOLUME_M3,
    deposition_rate_h: float = NATURAL_DEPOSITION_RATE_H,
    purifier_cadr_m3h: Optional[float] = None,
) -> Dict[str, object]:
    """Solve single-zone mass-balance ODE under constant-input assumptions over duration_hours."""
    t = _validate_finite_non_negative("duration_hours", duration_hours)
    v_m3 = _validate_finite_non_negative("room_volume_m3", room_volume_m3, allow_zero=False)
    k_dep = _validate_finite_non_negative("deposition_rate_h", deposition_rate_h)

    outdoor_is_provided = outdoor_pm25 is not None
    c_out = _validate_finite_non_negative("outdoor_pm25", outdoor_pm25) if outdoor_is_provided else 65.0

    measured_val: Optional[float] = None
    if measured_indoor_pm25 is not None:
        measured_val = _validate_finite_non_negative("measured_indoor_pm25", measured_indoor_pm25)

    if sensor_tolerance_pct is not None:
        tol_pct = _validate_finite_non_negative("sensor_tolerance_pct", sensor_tolerance_pct)
    else:
        tol_pct = None

    prof_ach, prof_p = _ventilation_and_penetration(profile, c_out)
    ach = _validate_finite_non_negative("air_exchange_rate_h", air_exchange_rate_h) if air_exchange_rate_h is not None else prof_ach
    if penetration_factor is not None:
        p_raw = _validate_finite_non_negative("penetration_factor", penetration_factor)
        if p_raw > 1.0:
            raise ValueError(f"penetration_factor must be <= 1.0 (got {penetration_factor}).")
        penetration = p_raw
    else:
        penetration = prof_p

    if emission_rate_ug_h is not None:
        s_total_ug_h = _validate_finite_non_negative("emission_rate_ug_h", emission_rate_ug_h)
        emission_status = "user_or_scenario_override"
    else:
        s_cook, s_incense, s_base = _indoor_emission_rate_ug_h(profile)
        s_total_ug_h = s_cook + s_incense + s_base
        emission_status = "assumed_from_cooking_and_incense"

    source_term_rate = s_total_ug_h / v_m3  # ug / (m3 * h)

    # Rated CADR directly quantifies clean air delivery rate (filter efficiency already included)
    if purifier_cadr_m3h is not None:
        rated_cadr = _validate_finite_non_negative("purifier_cadr_m3h", purifier_cadr_m3h)
        k_filter = rated_cadr / v_m3
        cadr_provenance = "user_provided_rated_cadr"
    elif profile.has_air_purifier:
        prof_cadr = _validate_finite_non_negative("profile.purifier_cadr_m3h", profile.purifier_cadr_m3h)
        if prof_cadr > 0.0:
            rated_cadr = prof_cadr
            cadr_provenance = "user_provided_rated_cadr"
        else:
            rated_cadr = DEFAULT_ASSUMED_RATED_CADR_M3H
            cadr_provenance = f"assumed_rated_cadr ({DEFAULT_ASSUMED_RATED_CADR_M3H:.0f} m3/h default HEPA)"
        k_filter = rated_cadr / v_m3
    else:
        rated_cadr = 0.0
        k_filter = 0.0
        cadr_provenance = "user_provided (no purifier)"

    # Initial condition C_in(0)
    if initial_indoor_pm25 is not None:
        c_init = _validate_finite_non_negative("initial_indoor_pm25", initial_indoor_pm25)
        init_status = "provided_initial_condition"
    elif measured_val is not None:
        c_init = measured_val
        init_status = "measured_current_sensor"
    else:
        denom_init = ach + k_dep
        c_init = (penetration * ach * c_out / denom_init) if denom_init > 0.0 else 0.0
        init_status = "assumed_outdoor_background_equilibrium (infiltration + deposition only; excludes indoor sources & purifier)"

    c_end, c_init_term, c_out_term, c_src_term, c_ss = _solve_analytical_ode(
        c_init=c_init,
        c_out=c_out,
        ach=ach,
        penetration=penetration,
        source_term_rate=source_term_rate,
        k_dep=k_dep,
        k_filt=k_filter,
        duration_hours=t,
    )
    c_no_purifier, _, _, _, _ = _solve_analytical_ode(
        c_init=c_init,
        c_out=c_out,
        ach=ach,
        penetration=penetration,
        source_term_rate=source_term_rate,
        k_dep=k_dep,
        k_filt=0.0,
        duration_hours=t,
    )
    filtration_benefit_exact = max(0.0, c_no_purifier - c_end)

    predicted_display = round(c_end, 1)
    measured_display = round(measured_val, 1) if measured_val is not None else None

    # Scenario uncertainty band: explicitly disclosed as an assumed illustrative range, not empirical CI
    scenario_unc_low = round(max(0.0, predicted_display * 0.70), 1)
    scenario_unc_high = round(predicted_display * 1.30, 1)
    scenario_unc_label = "Assumed illustrative +/-30% scenario uncertainty range (not statistically validated)"

    # Sensor uncertainty: calibration metadata is not captured by current IoT API; only shown if passed directly to solver
    if measured_val is not None:
        if tol_pct is not None:
            sensor_unc_range: Optional[List[float]] = [
                round(max(0.0, measured_val * (1.0 - tol_pct / 100.0)), 1),
                round(measured_val * (1.0 + tol_pct / 100.0), 1),
            ]
            sensor_unc_note = f"User-provided sensor specification tolerance: +/-{tol_pct:.1f}%."
        else:
            sensor_unc_range = None
            sensor_unc_note = "Sensor tolerance unavailable (not provided by IoT ingestion; no universal tolerance assumed)."
    else:
        sensor_unc_range = None
        sensor_unc_note = "No indoor physical sensor linked."

    return {
        "equation": "dC_in/dt = P * lambda * C_out + (S / V) - (lambda + k_dep + k_filter) * C_in",
        "units": "ug/m3 for all concentrations and contributions",
        "measured_indoor_pm25_ug_m3": measured_display,
        "predicted_indoor_pm25_ug_m3": predicted_display,
        "steady_state_pm25_ug_m3": round(c_ss, 1) if math.isfinite(c_ss) else None,
        "initial_indoor_contribution_ug_m3": round(c_init_term, 1),
        "outdoor_infiltration_contribution_ug_m3": round(c_out_term, 1),
        "indoor_source_contribution_ug_m3": round(c_src_term, 1),
        "filtration_benefit_ug_m3": round(filtration_benefit_exact, 1),
        "uncertainty_range_ug_m3": [scenario_unc_low, scenario_unc_high],
        "confidence_indicator": scenario_unc_label,
        "sensor_uncertainty_range_ug_m3": sensor_unc_range,
        "sensor_uncertainty_note": sensor_unc_note,
        "duration_hours": t,
        "is_sensor_measured": measured_val is not None,
        "unrounded_conservation_ug_m3": {
            "measured_indoor_pm25": measured_val,
            "initial_indoor_contribution": c_init_term,
            "outdoor_infiltration_contribution": c_out_term,
            "indoor_source_contribution": c_src_term,
            "predicted_indoor_pm25": c_end,
            "steady_state_pm25": c_ss if math.isfinite(c_ss) else None,
            "filtration_benefit": filtration_benefit_exact,
        },
        "parameters": {
            "outdoor_pm25_ug_m3": {
                "value": round(c_out, 1),
                "status": "measured_or_api" if outdoor_is_provided else "assumed",
            },
            "initial_indoor_pm25_ug_m3": {
                "value": round(c_init, 1),
                "status": init_status,
            },
            "air_exchange_rate_lambda_h": {
                "value": round(ach, 3),
                "status": "scenario_override" if air_exchange_rate_h is not None else "assumed_from_user_profile",
            },
            "penetration_factor_P": {
                "value": round(penetration, 3),
                "status": "scenario_override" if penetration_factor is not None else "assumed_from_user_profile",
            },
            "emission_rate_S_ug_h": {"value": round(s_total_ug_h, 1), "status": emission_status},
            "room_volume_V_m3": {"value": v_m3, "status": "assumed"},
            "deposition_rate_k_dep_h": {"value": k_dep, "status": "assumed"},
            "rated_purifier_cadr_m3_h": {"value": round(rated_cadr, 1), "status": cadr_provenance},
            "filtration_rate_k_filter_h": {"value": round(k_filter, 3), "status": cadr_provenance},
        },
        "assumptions": (
            "Assumes a well-mixed single-zone room with constant C_out, emission rate S, air exchange rate lambda, "
            "deposition k_dep, and rated purifier CADR (k_filter = CADR / V, no redundant filter-efficiency multiplier) "
            "over the modeled duration. Default C_in(0) assumes an outdoor-background equilibrium "
            "(infiltration + deposition only; excludes indoor emissions and purifier filtration) unless a sensor "
            "or initial condition is supplied. The +/-30% interval is an assumed illustrative uncertainty band."
        ),
        "limitations": (
            "Scenario outputs are physics-based estimates, not physical indoor sensor measurements. "
            "Real indoor concentrations depend on spatial room mixing, time-varying activities, and empirical airflow."
        ),
    }


def estimate_indoor_pm25(
    outdoor_pm25: Optional[float],
    profile: HouseholdProfile,
) -> Tuple[float, str, bool]:
    """Return (predicted_pm25_ug_m3, risk_band, used_ml_model=False)."""
    breakdown = solve_mass_balance_scenario(outdoor_pm25=outdoor_pm25, profile=profile)
    val = float(breakdown["predicted_indoor_pm25_ug_m3"])
    return val, _indoor_risk_band(val), False


def find_best_ventilation_windows(hourly: List[HourlyForecastPoint]) -> List[str]:
    scored = [(p.pm25, p.hour_label) for p in hourly if p.pm25 is not None]
    if not scored:
        return ["13:00-15:00 IST (typical afternoon mixing window; verify live AQI first)"]

    scored.sort(key=lambda x: x[0])
    top_hours = sorted({item[1] for item in scored[:3]})
    min_pm = scored[0][0]
    if min_pm > 120:
        return [
            f"Brief cross-ventilation only around {', '.join(top_hours)} IST "
            f"(lowest forecast ~{min_pm:.0f} ug/m3, still elevated)"
        ]
    return [f"{h} IST (~{next(p[0] for p in scored if p[1] == h):.0f} ug/m3)" for h in top_hours]


def assess_indoor_air(
    outdoor_pm25: Optional[float],
    hourly_forecast: List[HourlyForecastPoint],
    profile: HouseholdProfile,
    measured_indoor_pm25: Optional[float] = None,
) -> IndoorAssessment:
    is_sensor = measured_indoor_pm25 is not None
    breakdown = solve_mass_balance_scenario(
        outdoor_pm25=outdoor_pm25,
        profile=profile,
        duration_hours=1.0,
        measured_indoor_pm25=measured_indoor_pm25,
    )
    measured_disp = breakdown["measured_indoor_pm25_ug_m3"]
    predicted_disp = float(breakdown["predicted_indoor_pm25_ug_m3"])
    # Risk categorization uses live measurement when present, else modeled scenario prediction
    headline_val = float(measured_disp) if measured_disp is not None else predicted_disp
    risk = _indoor_risk_band(headline_val)

    sources: List[str] = []
    if (outdoor_pm25 or 0) > 60:
        sources.append(f"Outdoor PM2.5 infiltration ({profile.road_proximity.replace('_', ' ')})")
    if profile.cooking_fuel in ("lpg", "mixed", "biomass"):
        if not profile.has_kitchen_exhaust:
            sources.append(f"{profile.cooking_fuel.upper()} cooking without externally vented exhaust")
        else:
            sources.append(f"Residual {profile.cooking_fuel.upper()} cooking plumes")
    if profile.burns_incense_or_coils:
        sources.append("Incense / agarbatti / mosquito coil combustion")
    if not sources:
        sources.append("Baseline indoor resuspension & ambient background")

    windows = find_best_ventilation_windows(hourly_forecast)

    if (outdoor_pm25 or 0) >= 120:
        window_guidance = (
            "Outdoor PM2.5 is high. Keep road-facing windows closed during morning/evening peaks, "
            "control indoor cooking/incense smoke first, and air out briefly only during the cleanest afternoon window."
        )
    elif (outdoor_pm25 or 0) >= 60:
        window_guidance = (
            "Moderate-to-poor outdoor air. Keep windows closed during rush hours and ventilate "
            "for 15-20 minutes during the midday clean-air window."
        )
    else:
        window_guidance = (
            "Outdoor air is currently relatively cleaner than indoor cooking peaks. "
            "Use cross-ventilation while cooking and during midday."
        )

    recs: List[Dict[str, str]] = [
        {
            "tier": "Free",
            "title": "Wet-mop & damp-dust instead of dry sweeping",
            "detail": "Dry brooming resuspends settled coarse & fine dust back into breathing zones.",
        },
        {
            "tier": "Free",
            "title": "Timed ventilation schedule",
            "detail": f"Prefer brief window opening around: {windows[0]}.",
        },
    ]

    if profile.burns_incense_or_coils:
        recs.append({
            "tier": "Free",
            "title": "Pause indoor incense, agarbatti, or smoke coils",
            "detail": "Smoldering sticks release concentrated PM2.5 & VOCs indoors, especially when windows are shut.",
        })

    if not profile.has_kitchen_exhaust:
        recs.append({
            "tier": "Low-Cost",
            "title": "Ventilate kitchen during cooking & cover pans",
            "detail": "Open kitchen-side window or run an externally vented exhaust fan while frying/tadka; keep inner room doors shut.",
        })
    else:
        recs.append({
            "tier": "Free",
            "title": "Run kitchen exhaust 10 min before & 15 min after cooking",
            "detail": "Prevents NO2 and cooking ultrafine particles from lingering in living areas.",
        })

    if not profile.has_air_purifier:
        if profile.budget_tier in (BudgetTier.FREE, BudgetTier.LOW):
            recs.append({
                "tier": "Low-Cost",
                "title": "DIY Box-Fan + MERV-13 / HEPA Filter (Corsi-Rosenthal style)",
                "detail": "A properly sealed MERV-13 filter taped to a standard box fan lowers room PM2.5 at ~1/4th commercial purifier cost. Never leave unattended or block airflow.",
            })
        else:
            recs.append({
                "tier": "Higher Investment",
                "title": "True HEPA (H13) purifier sized to room CADR",
                "detail": "Choose non-ionizing mechanical HEPA (no ozone) sized for 4-5 air changes/hour in bedrooms.",
            })

    if is_sensor:
        sensor_note = (
            f"Current indoor sensor reading: {measured_disp} ug/m3 ({breakdown['sensor_uncertainty_note']}). "
            f"1-hour ODE scenario forecast from sensor state: {predicted_disp} ug/m3."
        )
    else:
        sensor_note = (
            f"1-hour physics scenario prediction ({breakdown['uncertainty_range_ug_m3'][0]}-"
            f"{breakdown['uncertainty_range_ug_m3'][1]} ug/m3 assumed illustrative range; not a physical sensor measurement)."
        )

    return IndoorAssessment(
        estimated_indoor_pm25=headline_val,
        measured_indoor_pm25_ug_m3=measured_disp,
        predicted_indoor_pm25_ug_m3=predicted_disp,
        indoor_risk_category=risk,
        is_sensor_measured=is_sensor,
        sensor_note=sensor_note,
        dominant_sources=sources,
        window_guidance=window_guidance,
        best_ventilation_windows=windows,
        recommendations=recs,
        physics_breakdown=breakdown,
    )
