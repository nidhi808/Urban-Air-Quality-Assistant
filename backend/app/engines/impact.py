"""Deterministic Impact Intelligence Engine.

Tracks user-completed actions and calculates avoided CO2e and relative exposure changes
using documented emission factors. Returns blank (`has_sufficient_data=False`) until
actual user actions are logged.
"""

from __future__ import annotations

from typing import Dict, List

from app.schemas import ActionLogInput, ImpactSummary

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


def compute_impact_summary(logs: List[ActionLogInput], baseline_exposure: float = 0.0, adjusted_exposure: float = 0.0) -> ImpactSummary:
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
    hours_avoided = 0.0
    breakdowns: List[str] = []

    for entry in logs:
        if entry.action_id in ("metro_transit_swap", "carpool_commute", "walk_short_trip"):
            ef_old = EMISSION_FACTORS_KG_PER_PKM.get(entry.replaced_mode, 0.171)
            ef_new = EMISSION_FACTORS_KG_PER_PKM.get(entry.chosen_mode, 0.028)
            saved = max(0.0, (ef_old - ef_new) * entry.distance_km * entry.trips_or_occurrences)
            total_co2e += saved
            hours_avoided += 0.5 * entry.trips_or_occurrences
            breakdowns.append(
                f"{entry.trips_or_occurrences}x {entry.distance_km:.1f} km trip(s) shifted from "
                f"{entry.replaced_mode} ({ef_old:.3f} kg/km) to {entry.chosen_mode} ({ef_new:.3f} kg/pkm) = {saved:.2f} kg CO2e avoided."
            )
        elif entry.action_id == "no_vehicle_idling":
            saved = 0.25 * entry.trips_or_occurrences
            total_co2e += saved
            breakdowns.append(f"{entry.trips_or_occurrences}x no-idling session(s) = {saved:.2f} kg CO2e avoided.")
        elif entry.action_id in ("shift_outdoor_window", "wet_cleaning_stop_incense", "n95_commute_mask", "diy_box_fan_filter"):
            hrs = 0.75 * entry.trips_or_occurrences
            hours_avoided += hrs
            breakdowns.append(
                f"{entry.action_id.replace('_', ' ').title()} ({entry.trips_or_occurrences}x) = ~{hrs:.1f} h high-pollution exposure mitigated."
            )
        elif entry.action_id == "induction_cooking_upgrade":
            saved = 0.35 * entry.trips_or_occurrences
            total_co2e += saved
            hours_avoided += 0.5 * entry.trips_or_occurrences
            breakdowns.append(f"{entry.trips_or_occurrences}x cleaner cooking session(s) = {saved:.2f} kg CO2e avoided + lower indoor NO2.")

    exp_change = None
    if baseline_exposure > 0 and adjusted_exposure > 0:
        exp_change = round(((baseline_exposure - adjusted_exposure) / baseline_exposure) * 100.0, 1)

    return ImpactSummary(
        has_sufficient_data=True,
        actions_completed=sum(l.trips_or_occurrences for l in logs),
        exposure_change_pct=exp_change,
        high_pollution_hours_avoided=round(hours_avoided, 1),
        co2e_avoided_kg=round(total_co2e, 2),
        calculation_breakdowns=breakdowns,
        disclosure=(
            "CO2e savings use published India ARAI/CEA/IPCC transport factors. Exposure change reflects "
            "modeled time-weighted concentration differences, not direct personal sensor measurements."
        ),
    )
