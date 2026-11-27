"""Budget-aware Sustainable Alternatives recommender.

Explicitly separates actions that reduce personal exposure from those that reduce emissions.
"""

from __future__ import annotations

from typing import List

from app.config import CITIES
from app.schemas import BudgetTier, HouseholdProfile, SustainableActionItem


def build_sustainable_catalog(profile: HouseholdProfile, city_id: str) -> List[SustainableActionItem]:
    city = CITIES.get(city_id, CITIES["mumbai"])
    transit_str = ", ".join(city.local_transit_options[:2])

    return [
        SustainableActionItem(
            action_id="shift_outdoor_window",
            title="Time-shift outdoor exercise to cleanest afternoon window",
            description="Avoids morning/evening winter temperature inversion peaks when surface PM2.5 concentrates.",
            budget_tier=BudgetTier.FREE,
            goal_type="exposure",
            estimated_co2e_kg_per_week=0.0,
            estimated_exposure_reduction_note="Reduces peak outdoor PM2.5 inhalation during vigorous breathing.",
            how_calculated="Compares hourly forecast PM2.5 at preferred hour vs. daily minimum window x activity multiplier.",
        ),
        SustainableActionItem(
            action_id="no_vehicle_idling",
            title="Turn off vehicle engine at signals > 30 sec & school gates",
            description="Eliminates localized tailpipe NO2 and ultrafine particle spikes around children and pedestrians.",
            budget_tier=BudgetTier.FREE,
            goal_type="both",
            estimated_co2e_kg_per_week=1.4,
            estimated_exposure_reduction_note="Cuts hyperlocal curbside NO2/PM around school drop-offs.",
            how_calculated="Assumes ~10 min/day idling avoided x 0.14 kg CO2e/min petrol idling factor.",
        ),
        SustainableActionItem(
            action_id="wet_cleaning_stop_incense",
            title="Wet-mop floors & pause indoor incense/mosquito coils",
            description="Prevents dust resuspension and eliminates major indoor combustion PM2.5 sources at zero cost.",
            budget_tier=BudgetTier.FREE,
            goal_type="exposure",
            estimated_co2e_kg_per_week=0.2,
            estimated_exposure_reduction_note="Avoids ~15–25 ug/m3 indoor PM2.5 buildup during closed-window days.",
            how_calculated="Estimated from indoor mass-balance source term for combustion sticks + resuspension.",
        ),
        SustainableActionItem(
            action_id="metro_transit_swap",
            title=f"Shift 3 solo commutes/week to {transit_str}",
            description="Lowers road-corridor emissions and reduces per-commuter NOx/PM tailpipe contribution.",
            budget_tier=BudgetTier.LOW,
            goal_type="both",
            estimated_co2e_kg_per_week=8.6,
            estimated_exposure_reduction_note="Enclosed AC metro coaches often reduce on-road PM2.5 exposure vs. open two-wheelers.",
            how_calculated="3 round trips x 20 km x (0.171 kg CO2e/km petrol car - 0.028 kg CO2e/pkm metro).",
        ),
        SustainableActionItem(
            action_id="n95_commute_mask",
            title="Use fitted N95 / FFP2 mask on high-PM2.5 commute days",
            description="Effective filtration for PM2.5 during severe winter smog days (unlike cloth/surgical masks).",
            budget_tier=BudgetTier.LOW,
            goal_type="exposure",
            estimated_co2e_kg_per_week=0.0,
            estimated_exposure_reduction_note="Filters ~80–90% of fine particulate matter when properly sealed.",
            how_calculated="Applies standard N95 filtration efficiency factor (0.85) to commute exposure slots.",
        ),
        SustainableActionItem(
            action_id="diy_box_fan_filter",
            title="Build a DIY Box-Fan + MERV-13 / HEPA filter unit",
            description="Low-cost bedroom clean-air zone for families without a commercial purifier (~Rs 2,000–3,500).",
            budget_tier=BudgetTier.LOW,
            goal_type="exposure",
            estimated_co2e_kg_per_week=0.0,
            estimated_exposure_reduction_note="Provides meaningful particulate decay in closed rooms when sealed correctly.",
            how_calculated="Indoor mass-balance CADR decay model (~180–250 m3/h clean air delivery rate).",
        ),
        SustainableActionItem(
            action_id="induction_cooking_upgrade",
            title="Shift high-heat boiling/simmering to electric induction + exhaust",
            description="Reduces indoor NO2 and particulate plumes compared with unvented gas combustion.",
            budget_tier=BudgetTier.MEDIUM,
            goal_type="both",
            estimated_co2e_kg_per_week=2.1,
            estimated_exposure_reduction_note="Reduces kitchen NO2 and combustion PM spikes while cooking.",
            how_calculated="Compares LPG combustion emission factor vs. CEA grid electricity factor with induction thermal efficiency.",
        ),
        SustainableActionItem(
            action_id="certified_hepa_monitor",
            title="Certified True-HEPA (H13) purifier + calibrated indoor PM2.5 monitor",
            description="Continuous automated bedroom filtration with real-time verification (avoid ionizers/ozone generators).",
            budget_tier=BudgetTier.HIGH,
            goal_type="exposure",
            estimated_co2e_kg_per_week=0.0,
            estimated_exposure_reduction_note="Sustains 50–70% indoor PM2.5 reduction in closed bedrooms.",
            how_calculated="Room CADR sizing for 4–5 air changes per hour based on room volume.",
        ),
    ]
