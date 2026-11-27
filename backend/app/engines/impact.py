"""Deterministic Impact Intelligence Engine.

Tracks user-completed actions and calculates avoided CO2e and exposure-mitigated time
using explicit user inputs and documented emission factors. Distinguishes true 0.0
savings from unavailable/not-applicable metrics (`None`), and never substitutes default
transport car->metro trips for non-transport actions or missing inputs.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from app.schemas import (
    EXPOSURE_ONLY_ACTION_IDS,
    NO_IDLING_ACTION_ID,
    TRANSPORT_ACTION_IDS,
    ActionLogInput,
    ImpactSummary,
)

# Documented Transport Emission Factors (kg CO2e per passenger-km, India ARAI/IPCC/CEA reference)
EMISSION_FACTORS_KG_PER_PKM: Dict[str, float] = {
    "petrol_car": 0.171,
    "diesel_car": 0.165,
    "two_wheeler": 0.062,
    "auto_rickshaw": 0.082,
    "bus": 0.045,
    "metro": 0.028,
    "train": 0.025,
    "walk": 0.0,
    "cycle": 0.0,
}

# Documented Fuel-Idle Emission Factors (kg CO2e per minute, derived from typical urban idle burn x IPCC fuel CO2 factors)
IDLING_EMISSION_KG_PER_MIN: Dict[str, float] = {
    "petrol_car": 0.027,     # ~0.7 L/h idle petrol x 2.31 kg CO2/L
    "diesel_car": 0.024,     # ~0.55 L/h idle diesel x 2.68 kg CO2/L
    "auto_rickshaw": 0.012,  # ~0.32 L/h small 4-stroke/CNG idle
    "two_wheeler": 0.008,    # ~0.2 L/h idle petrol x 2.31 kg CO2/L
    "bus": 0.075,            # ~1.7 L/h heavy-duty idle diesel x 2.68 kg CO2/L
}


def compute_impact_summary(
    logs: List[ActionLogInput],
    baseline_exposure: Optional[float] = 0.0,
    adjusted_exposure: Optional[float] = 0.0,
) -> ImpactSummary:
    if not logs:
        return ImpactSummary(
            has_sufficient_data=False,
            actions_completed=0,
            exposure_change_pct=None,
            high_pollution_hours_avoided=None,
            co2e_avoided_kg=None,
            calculation_breakdowns=[],
            disclosure=(
                "Impact metrics remain blank (--) until you log completed actions and "
                "a baseline household routine is available for comparison."
            ),
        )

    total_co2e = 0.0
    any_co2e_quantified = False
    hours_avoided = 0.0
    any_hours_quantified = False
    breakdowns: List[str] = []

    for entry in logs:
        label = entry.action_id.replace("_", " ").title()
        if entry.action_id in TRANSPORT_ACTION_IDS:
            if (
                entry.distance_km is not None
                and entry.replaced_mode in EMISSION_FACTORS_KG_PER_PKM
                and entry.chosen_mode in EMISSION_FACTORS_KG_PER_PKM
            ):
                ef_old = EMISSION_FACTORS_KG_PER_PKM[entry.replaced_mode]
                ef_new = EMISSION_FACTORS_KG_PER_PKM[entry.chosen_mode]
                saved = max(0.0, (ef_old - ef_new) * entry.distance_km * entry.trips_or_occurrences)
                total_co2e += saved
                any_co2e_quantified = True
                note_extra = ""
                if ef_new >= ef_old and entry.distance_km > 0:
                    note_extra = " (chosen mode emission factor is not lower than replaced mode; clamped at 0.00 kg)"
                breakdowns.append(
                    f"{entry.trips_or_occurrences}x {entry.distance_km:.1f} km {label}: "
                    f"{entry.replaced_mode} ({ef_old:.3f} kg/pkm) -> {entry.chosen_mode} ({ef_new:.3f} kg/pkm) "
                    f"= {saved:.2f} kg CO2e avoided{note_extra}."
                )
            else:
                breakdowns.append(
                    f"{entry.trips_or_occurrences}x {label}: logged without complete distance/mode inputs "
                    "(CO2e savings marked unavailable; no default trip assumed)."
                )
            if entry.duration_minutes is not None and entry.duration_minutes > 0:
                hrs = (entry.duration_minutes / 60.0) * entry.trips_or_occurrences
                hours_avoided += hrs
                any_hours_quantified = True

        elif entry.action_id == NO_IDLING_ACTION_ID:
            if (
                entry.duration_minutes is not None
                and entry.replaced_mode in IDLING_EMISSION_KG_PER_MIN
            ):
                idle_ef = IDLING_EMISSION_KG_PER_MIN[entry.replaced_mode]
                saved = max(0.0, idle_ef * entry.duration_minutes * entry.trips_or_occurrences)
                total_co2e += saved
                any_co2e_quantified = True
                breakdowns.append(
                    f"{entry.trips_or_occurrences}x {entry.duration_minutes:.0f} min {label} "
                    f"({entry.replaced_mode}, {idle_ef:.3f} kg CO2e/min) = {saved:.2f} kg CO2e avoided."
                )
            else:
                breakdowns.append(
                    f"{entry.trips_or_occurrences}x {label}: logged without idling minutes or vehicle type "
                    "(CO2e savings marked unavailable)."
                )

        elif entry.action_id in EXPOSURE_ONLY_ACTION_IDS:
            co2e_note = (
                "CO2e not quantified (grid-mix dependent vs. LPG/biomass)"
                if entry.action_id == "induction_cooking_upgrade"
                else "exposure-focused action; transport CO2e not applicable"
            )
            if entry.duration_minutes is not None and entry.duration_minutes > 0:
                hrs = (entry.duration_minutes / 60.0) * entry.trips_or_occurrences
                hours_avoided += hrs
                any_hours_quantified = True
                breakdowns.append(
                    f"{label} ({entry.trips_or_occurrences}x, {entry.duration_minutes:.0f} min each) = "
                    f"{hrs:.1f} h exposure-mitigated time logged ({co2e_note})."
                )
            else:
                breakdowns.append(
                    f"{label} ({entry.trips_or_occurrences}x): action recorded without duration input "
                    f"({co2e_note})."
                )

    exp_change = None
    if (
        baseline_exposure is not None
        and adjusted_exposure is not None
        and baseline_exposure > 0
        and adjusted_exposure >= 0
    ):
        exp_change = round(((baseline_exposure - adjusted_exposure) / baseline_exposure) * 100.0, 1)

    return ImpactSummary(
        has_sufficient_data=True,
        actions_completed=sum(l.trips_or_occurrences for l in logs),
        exposure_change_pct=exp_change,
        high_pollution_hours_avoided=round(hours_avoided, 1) if any_hours_quantified else None,
        co2e_avoided_kg=round(total_co2e, 2) if any_co2e_quantified else None,
        calculation_breakdowns=breakdowns,
        disclosure=(
            "Transport and idling CO2e savings use published India ARAI/CEA/IPCC factors with your entered inputs. "
            "Exposure-only actions (HEPA filtration, N95 masks, source control, induction upgrade) do not receive "
            "transport CO2e credits; '--' indicates unquantified or not-applicable metrics rather than zero."
        ),
    )
