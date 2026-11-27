"""Comparative Evaluation Benchmark: System A (Generic AQI) vs System B (Personalized Assistant)."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import ROOT_DIR
from app.engines.routine_planner import generate_clean_air_action_plan
from app.schemas import (
    AirQualityOverview,
    BudgetTier,
    DataSourceTier,
    FamilyMemberInput,
    FamilyRole,
    FreshnessStatus,
    HouseholdProfile,
    MLForecastSummary,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


def generic_aqi_system(aqi: int) -> list[str]:
    if aqi > 200:
        return [
            "Air quality is Poor. Avoid going outside.",
            "Wear an N95 mask.",
            "Consider buying an air purifier.",
        ]
    return ["Air quality is acceptable. Monitor updates."]


def run_benchmark() -> None:
    survey_path = ROOT_DIR / "data" / "survey" / "household_survey_schema.json"
    scenarios = json.loads(survey_path.read_text(encoding="utf-8"))["seed_scenarios"]

    sample_aq = AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.GROUND_STATION,
        freshness=FreshnessStatus.LIVE,
        is_ground_measured=True,
        last_measured_ist="2026-11-26 09:00 IST",
        age_minutes=15,
        station=StationMetadata(station_name="Bandra Kurla Complex", provider="CPCB / OGD", distance_km=2.8),
        naqi=285,
        naqi_category="Poor",
        prominent_pollutant="PM25",
        naqi_validity_note="Computed using official CPCB NAQI linear breakpoints.",
        pollutants=PollutantSet(pm25=115.0, pm10=190.0, no2=62.0),
        weather=WeatherSnapshot(temperature_c=24.0, relative_humidity_pct=68.0, wind_speed_kmh=5.2, inversion_risk="high"),
        hourly_forecast=[],
        ml_forecast=MLForecastSummary(horizon_1h_pm25=110.0, horizon_6h_pm25=82.0, horizon_24h_pm25=98.0),
    )

    print("=== System A (Generic AQI) vs System B (Personalized Action Intelligence) ===")
    print("System A Output for ALL families:", generic_aqi_system(sample_aq.naqi or 0))

    for sc in scenarios:
        prof = HouseholdProfile(
            profile_id=sc["scenario_name"].lower().replace(" ", "_"),
            city_id=sc["city_id"],
            household_size=sc["household_size"],
            cooking_fuel=sc["cooking_fuel"],
            has_kitchen_exhaust=sc["has_kitchen_exhaust"],
            burns_incense_or_coils=sc["burns_incense_or_coils"],
            has_air_purifier=sc["has_air_purifier"],
            road_proximity=sc["road_proximity"],
            window_type=sc["window_type"],
            budget_tier=BudgetTier(sc["budget_tier"]),
            members=[
                FamilyMemberInput(name="Member 1", role=FamilyRole.COMMUTING_ADULT, commute_mode="car", commute_minutes_one_way=35),
                FamilyMemberInput(name="Member 2", role=FamilyRole.WFH_ADULT),
            ],
        )
        plan = generate_clean_air_action_plan(sample_aq, prof)
        print(f"\nScenario: {sc['scenario_name']} (budget={sc['budget_tier']})")
        print(f"  Modeled Indoor PM2.5: {plan.indoor_assessment.estimated_indoor_pm25} ug/m3 ({plan.indoor_assessment.indoor_risk_category})")
        print(f"  Top Feasible Actions: {[a.title for a in plan.top_priority_actions[:3]]}")


if __name__ == "__main__":
    run_benchmark()
