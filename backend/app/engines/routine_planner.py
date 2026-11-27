"""Adaptive multi-member Daily Routine Generator & Clean Air Action Plan builder."""

from __future__ import annotations

from typing import Dict, List, Optional

from app.engines.exposure import (
    COMMUTE_EXPOSURE_MULTIPLIER,
    compute_slot_exposure,
    sum_exposure,
)
from app.engines.indoor_advisor import assess_indoor_air
from app.engines.sustainability import build_sustainable_catalog
from app.schemas import (
    AirQualityOverview,
    CleanAirActionPlan,
    ExposureSlot,
    FamilyMemberInput,
    FamilyRole,
    HouseholdProfile,
    MemberRoutinePlan,
)


def default_mumbai_family() -> HouseholdProfile:
    return HouseholdProfile(
        profile_id="default_mumbai_family",
        city_id="mumbai",
        household_size=4,
        cooking_fuel="lpg",
        has_kitchen_exhaust=False,
        burns_incense_or_coils=True,
        has_air_purifier=False,
        road_proximity="main_road",
        window_type="openable",
        budget_tier="low",
        members=[
            FamilyMemberInput(
                name="Kids (School-going)",
                role=FamilyRole.SCHOOL_CHILD,
                commute_mode="bus",
                commute_minutes_one_way=30,
                preferred_outdoor_hour=16,
                outdoor_duration_minutes=60,
                outdoor_intensity="vigorous",
                mask_type="none",
            ),
            FamilyMemberInput(
                name="Commuting Parent",
                role=FamilyRole.COMMUTING_ADULT,
                commute_mode="car",
                commute_minutes_one_way=45,
                preferred_outdoor_hour=7,
                outdoor_duration_minutes=40,
                outdoor_intensity="vigorous",
                mask_type="none",
            ),
            FamilyMemberInput(
                name="WFH Parent",
                role=FamilyRole.WFH_ADULT,
                commute_mode="none",
                commute_minutes_one_way=0,
                preferred_outdoor_hour=8,
                outdoor_duration_minutes=30,
                outdoor_intensity="light",
                mask_type="none",
            ),
        ],
    )


def _hourly_pm25_lookup(aq: AirQualityOverview) -> Dict[int, float]:
    by_hour: Dict[int, float] = {}
    for pt in aq.hourly_forecast:
        if pt.pm25 is not None and len(pt.hour_label) >= 2:
            try:
                hr = int(pt.hour_label[:2])
                by_hour[hr] = pt.pm25
            except ValueError:
                pass
    return by_hour


def _plan_for_member(
    member: FamilyMemberInput,
    aq: AirQualityOverview,
    indoor_pm25: float,
    hourly_map: Dict[int, float],
) -> MemberRoutinePlan:
    c_out_now = aq.pollutants.pm25 or 75.0
    c_pref = hourly_map.get(member.preferred_outdoor_hour, c_out_now)
    c_commute = hourly_map.get(9, c_out_now)

    best_hour = min(hourly_map, key=lambda h: hourly_map[h]) if hourly_map else 14
    best_pm25 = hourly_map.get(best_hour, c_out_now * 0.78)

    out_hrs = max(0.25, member.outdoor_duration_minutes / 60.0)
    commute_hrs = (member.commute_minutes_one_way * 2) / 60.0
    indoor_hrs = max(4.0, 16.0 - out_hrs - commute_hrs)

    # Baseline schedule exposure
    base_slots: List[ExposureSlot] = [
        ExposureSlot(
            time_label=f"{member.preferred_outdoor_hour:02d}:00",
            activity=f"Outdoor activity ({member.outdoor_intensity})",
            environment="Outdoor",
            pm25_used=round(c_pref, 1),
            duration_hours=round(out_hrs, 2),
            relative_exposure=compute_slot_exposure(c_pref, out_hrs, member.outdoor_intensity, member.mask_type),
        ),
    ]
    if commute_hrs > 0:
        c_mult = COMMUTE_EXPOSURE_MULTIPLIER.get(member.commute_mode, 1.0)
        base_slots.append(
            ExposureSlot(
                time_label="09:00 & 18:30",
                activity=f"Commute ({member.commute_mode})",
                environment="Traffic corridor",
                pm25_used=round(c_commute * c_mult, 1),
                duration_hours=round(commute_hrs, 2),
                relative_exposure=compute_slot_exposure(c_commute, commute_hrs, "light", member.mask_type, c_mult),
            )
        )
    base_slots.append(
        ExposureSlot(
            time_label="Day / Night",
            activity="Indoors at home / school / office",
            environment="Indoor",
            pm25_used=indoor_pm25,
            duration_hours=round(indoor_hrs, 2),
            relative_exposure=compute_slot_exposure(indoor_pm25, indoor_hrs, "rest", "none"),
        )
    )

    # Adjusted schedule (smart swap based on air quality)
    adj_slots: List[ExposureSlot] = []
    recs: List[str] = []

    if c_pref >= 90:
        # Move strenuous activity indoors
        adj_outdoor_pm = indoor_pm25
        adj_slots.append(
            ExposureSlot(
                time_label=f"{member.preferred_outdoor_hour:02d}:00",
                activity="Shifted exercise / play indoors",
                environment="Indoor (protected)",
                pm25_used=round(adj_outdoor_pm, 1),
                duration_hours=round(out_hrs, 2),
                relative_exposure=compute_slot_exposure(adj_outdoor_pm, out_hrs, "moderate", "none"),
            )
        )
        recs.append(
            f"Outdoor PM2.5 around {member.preferred_outdoor_hour:02d}:00 is high (~{c_pref:.0f} ug/m3); "
            "shift strenuous exercise indoors today."
        )
    elif c_pref > best_pm25 * 1.15:
        adj_slots.append(
            ExposureSlot(
                time_label=f"{best_hour:02d}:00",
                activity=f"Time-shifted outdoor activity ({member.outdoor_intensity})",
                environment="Outdoor (cleaner window)",
                pm25_used=round(best_pm25, 1),
                duration_hours=round(out_hrs, 2),
                relative_exposure=compute_slot_exposure(best_pm25, out_hrs, member.outdoor_intensity, member.mask_type),
            )
        )
        recs.append(
            f"Shift outdoor activity from {member.preferred_outdoor_hour:02d}:00 (~{c_pref:.0f} ug/m3) "
            f"to {best_hour:02d}:00 (~{best_pm25:.0f} ug/m3)."
        )
    else:
        adj_slots.append(base_slots[0])
        recs.append(f"Current outdoor window ({member.preferred_outdoor_hour:02d}:00) is near the daily low; keep exertion light-to-moderate.")

    if commute_hrs > 0:
        better_mode = "metro" if member.commute_mode in ("car", "two_wheeler", "bus") else member.commute_mode
        better_mult = COMMUTE_EXPOSURE_MULTIPLIER.get(better_mode, 0.75)
        rec_mask = "n95" if c_commute >= 90 else member.mask_type
        adj_slots.append(
            ExposureSlot(
                time_label="Off-peak / Metro",
                activity=f"Cleaner commute ({better_mode}{', N95' if rec_mask == 'n95' else ''})",
                environment="Transit / Low-exposure corridor",
                pm25_used=round(c_commute * better_mult, 1),
                duration_hours=round(commute_hrs, 2),
                relative_exposure=compute_slot_exposure(c_commute, commute_hrs, "light", rec_mask, better_mult),
            )
        )
        if member.commute_mode in ("car", "two_wheeler"):
            recs.append(f"Swap solo {member.commute_mode.replace('_', ' ')} for Metro/public transit or less-congested corridor to cut both exposure and tailpipe emissions.")
        if c_commute >= 90:
            recs.append("Wear a well-fitted N95 mask during high-traffic street segments (surgical/cloth masks block limited PM2.5).")

    # Indoor improvement assuming basic source control (~20% lower indoor PM2.5)
    improved_indoor = round(max(6.0, indoor_pm25 * 0.80), 1)
    adj_slots.append(
        ExposureSlot(
            time_label="Day / Night",
            activity="Indoors with source control & timed ventilation",
            environment="Indoor (managed)",
            pm25_used=improved_indoor,
            duration_hours=round(indoor_hrs, 2),
            relative_exposure=compute_slot_exposure(improved_indoor, indoor_hrs, "rest", "none"),
        )
    )

    if member.role == FamilyRole.SCHOOL_CHILD:
        recs.append("Coordinate with school on moving morning assembly/PE indoors whenever local PM2.5 exceeds 90 ug/m3.")
    elif member.role == FamilyRole.WFH_ADULT:
        recs.append("Manage indoor sources (kitchen exhaust on during cooking, pause incense, damp-mop dust) and ventilate only in the clean midday window.")

    base_total = sum_exposure(base_slots)
    adj_total = sum_exposure(adj_slots)
    pct_red = round(((base_total - adj_total) / base_total) * 100.0, 1) if base_total > 0 else None

    headline = (
        f"Estimated {pct_red:.0f}% lower daily relative exposure ({base_total:.0f} -> {adj_total:.0f} ug-hr/m3 equiv.)"
        if pct_red is not None and pct_red > 0
        else "Maintain baseline precautions and monitor hourly updates."
    )

    return MemberRoutinePlan(
        member_name=member.name,
        role=member.role.value,
        baseline_exposure=base_total,
        adjusted_exposure=adj_total,
        estimated_reduction_pct=pct_red,
        headline=headline,
        recommendations=recs,
        schedule_slots=adj_slots,
    )


def generate_clean_air_action_plan(
    aq: AirQualityOverview,
    profile: HouseholdProfile,
    measured_indoor_pm25: Optional[float] = None,
) -> CleanAirActionPlan:
    """Central orchestration generating the Personalized Daily Clean Air Action Plan."""
    indoor = assess_indoor_air(aq.pollutants.pm25, aq.hourly_forecast, profile, measured_indoor_pm25)
    hourly_map = _hourly_pm25_lookup(aq)

    members = profile.members or default_mumbai_family().members
    member_plans = [_plan_for_member(m, aq, indoor.estimated_indoor_pm25, hourly_map) for m in members]

    catalog = build_sustainable_catalog(profile, aq.city_id)
    # Prioritize actions matching user's budget tier first
    tier_order = {"free": 0, "low": 1, "medium": 2, "high": 3}
    user_cap = tier_order.get(profile.budget_tier.value, 1)
    feasible = [item for item in catalog if tier_order.get(item.budget_tier.value, 3) <= user_cap]
    top_priority = (feasible or catalog)[:4]

    return CleanAirActionPlan(
        city_id=aq.city_id,
        city_name=aq.city_name,
        naqi=aq.naqi,
        naqi_category=aq.naqi_category,
        freshness=aq.freshness,
        indoor_assessment=indoor,
        member_plans=member_plans,
        top_priority_actions=top_priority,
        sustainable_catalog=catalog,
        scientific_note=(
            "Exposure numbers are modeled relative exposure-risk indicators (concentration x duration x activity), "
            "not medical/clinical dose measurements. Personal exposure reduction and CO2e emission savings are tracked separately."
        ),
    )
