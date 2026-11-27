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
            estimated_co2e_kg_per_week=None,
            estimated_exposure_reduction_note="Reduces peak outdoor PM2.5 inhalation during vigorous breathing.",
            how_calculated="Compares hourly forecast PM2.5 at preferred hour vs. daily minimum window x activity multiplier. Exposure-focused (CO2e savings not applicable).",
        ),
        SustainableActionItem(
            action_id="no_vehicle_idling",
            title="Turn off vehicle engine at signals > 30 sec & school gates",
            description="Eliminates localized tailpipe NO2 and ultrafine particle spikes around children and pedestrians.",
            budget_tier=BudgetTier.FREE,
            goal_type="both",
            estimated_co2e_kg_per_week=1.89,
            estimated_exposure_reduction_note="Cuts hyperlocal curbside NO2/PM around school drop-offs.",
            how_calculated="Reference example: 70 min/week petrol car idling avoided x 0.027 kg CO2e/min (~0.7 L/h idle burn, IPCC petrol factor). Logged savings use your entered minutes and vehicle type.",
        ),
        SustainableActionItem(
            action_id="wet_cleaning_stop_incense",
            title="Wet-mop floors & pause indoor incense/mosquito coils",
            description="Prevents dust resuspension and eliminates major indoor combustion PM2.5 sources at zero cost.",
            budget_tier=BudgetTier.FREE,
            goal_type="exposure",
            estimated_co2e_kg_per_week=None,
            estimated_exposure_reduction_note="Removes modeled indoor incense source (~3,200 ug/h) and resuspension in the single-zone mass-balance model.",
            how_calculated="Derived from indoor mass-balance source term for combustion sticks + resuspension. Exposure-focused (CO2e savings not quantified).",
        ),
        SustainableActionItem(
            action_id="metro_transit_swap",
            title=f"Shift 3 solo commutes/week to {transit_str}",
            description="Lowers road-corridor emissions and reduces per-commuter NOx/PM tailpipe contribution.",
            budget_tier=BudgetTier.LOW,
            goal_type="both",
            estimated_co2e_kg_per_week=8.58,
            estimated_exposure_reduction_note="Enclosed AC metro coaches often reduce on-road PM2.5 exposure vs. open two-wheelers.",
            how_calculated="Reference example: 60 pkm/week (e.g., 3x20 km) x (0.171 petrol car - 0.028 metro kg CO2e/pkm). Logged savings use your entered distance and modes.",
        ),
        SustainableActionItem(
            action_id="n95_commute_mask",
            title="Use fitted N95 / FFP2 mask on high-PM2.5 commute days",
            description="Effective filtration for PM2.5 during severe winter smog days (unlike cloth/surgical masks).",
            budget_tier=BudgetTier.LOW,
            goal_type="exposure",
            estimated_co2e_kg_per_week=None,
            estimated_exposure_reduction_note="Applies standard N95 filtration efficiency (0.85) in exposure scoring when properly sealed.",
            how_calculated="Applies N95 filtration efficiency factor (0.85) to commute exposure slots. Exposure-focused (CO2e savings not applicable).",
        ),
        SustainableActionItem(
            action_id="diy_box_fan_filter",
            title="Build a DIY Box-Fan + MERV-13 / HEPA filter unit",
            description="Low-cost bedroom clean-air zone for families without a commercial purifier (~Rs 2,000–3,500).",
            budget_tier=BudgetTier.LOW,
            goal_type="exposure",
            estimated_co2e_kg_per_week=None,
            estimated_exposure_reduction_note="Provides particulate decay in closed rooms when sealed correctly (grid power consumed; no CO2e savings).",
            how_calculated="Indoor mass-balance CADR decay model (~180–250 m3/h clean air delivery rate). Exposure-focused (does not generate transport CO2e savings).",
        ),
        SustainableActionItem(
            action_id="induction_cooking_upgrade",
            title="Shift high-heat boiling/simmering to electric induction + exhaust",
            description="Reduces indoor NO2 and particulate plumes compared with unvented gas combustion.",
            budget_tier=BudgetTier.MEDIUM,
            goal_type="exposure",
            estimated_co2e_kg_per_week=None,
            estimated_exposure_reduction_note="Lowers modeled indoor cooking PM2.5/NO2 emission spikes compared with unvented gas/biomass.",
            how_calculated="Indoor source reduction modeled via cooking emission term; CO2e impact vs. LPG depends on local electricity grid mix (CEA) and is not claimed as fixed savings.",
        ),
        SustainableActionItem(
            action_id="certified_hepa_monitor",
            title="Certified True-HEPA (H13) purifier + calibrated indoor PM2.5 monitor",
            description="Continuous automated bedroom filtration with real-time verification (avoid ionizers/ozone generators).",
            budget_tier=BudgetTier.HIGH,
            goal_type="exposure",
            estimated_co2e_kg_per_week=None,
            estimated_exposure_reduction_note="Lowers closed-room PM2.5 via k_filter = CADR / V in the mass-balance model (electricity-consuming; no CO2e savings).",
            how_calculated="Room CADR sizing (k_filter = rated CADR / room volume V). Exposure-focused (does not reduce transport CO2e).",
        ),
    ]
