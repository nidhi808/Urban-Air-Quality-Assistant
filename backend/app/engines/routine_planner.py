"""Adaptive multi-member Daily Routine Generator & Clean Air Action Plan builder."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from app.engines.exposure import (
    COMMUTE_EXPOSURE_MULTIPLIER,
    compute_slot_exposure,
    sum_exposure,
)
from app.engines.indoor_advisor import assess_indoor_air, solve_mass_balance_scenario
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
    """Build clock-hour PM2.5 lookup prioritizing upcoming forecast hours over past-24h points."""
    from datetime import datetime, timedelta
    from app.data_providers.validator import IST, parse_timestamp_ist

    now_cutoff = datetime.now(IST) - timedelta(minutes=30)
    upcoming_by_hour: Dict[int, float] = {}
    fallback_by_hour: Dict[int, float] = {}

    for pt in aq.hourly_forecast:
        if pt.pm25 is None or not math.isfinite(pt.pm25) or pt.pm25 < 0.0 or len(pt.hour_label) < 2:
            continue
        try:
            hr = int(pt.hour_label[:2])
        except ValueError:
            continue
        val = float(pt.pm25)
        fallback_by_hour[hr] = val
        ts = parse_timestamp_ist(pt.timestamp_ist)
        if ts is not None and ts >= now_cutoff and hr not in upcoming_by_hour:
            upcoming_by_hour[hr] = val

    return {**fallback_by_hour, **upcoming_by_hour}


def _resolve_outdoor_reference(
    aq: AirQualityOverview,
    hourly_map: Dict[int, float],
) -> Tuple[Optional[float], str]:
    raw = aq.pollutants.pm25
    if raw is not None and math.isfinite(raw) and raw >= 0.0:
        src = "measured_outdoor" if aq.is_ground_measured else "cams_outdoor_model"
        return float(raw), src
    if hourly_map:
        first_hr = sorted(hourly_map.keys())[0]
        return float(hourly_map[first_hr]), "cams_outdoor_forecast"
    return None, "unavailable"


def _estimate_indoor_scenarios(
    outdoor_pm25_for_ode: Optional[float],
    outdoor_source: str,
    profile: HouseholdProfile,
    indoor_hrs: float,
    measured_indoor_pm25: Optional[float],
) -> Dict[str, object]:
    """Reuse indoor_advisor.solve_mass_balance_scenario for baseline vs. managed indoor PM2.5."""
    has_sensor = (
        measured_indoor_pm25 is not None
        and math.isfinite(measured_indoor_pm25)
        and measured_indoor_pm25 >= 0.0
    )
    sensor_val = round(float(measured_indoor_pm25), 1) if has_sensor else None

    if outdoor_pm25_for_ode is None:
        return {
            "baseline_pm25": sensor_val,
            "baseline_source": "measured_indoor_sensor" if has_sensor else "unavailable",
            "baseline_note": (
                f"Live IoT indoor sensor reading ({sensor_val} ug/m3); outdoor PM2.5 unavailable so indoor infiltration ODE was not run."
                if has_sensor
                else "Outdoor PM2.5 and indoor sensor readings are both unavailable; indoor PM2.5 cannot be estimated."
            ),
            "managed_pm25": None,
            "managed_source": "unavailable",
            "managed_note": "Managed indoor ODE scenario requires outdoor PM2.5 input and is unavailable.",
            "applied_controls": [],
        }

    base_ode = solve_mass_balance_scenario(
        outdoor_pm25=outdoor_pm25_for_ode,
        profile=profile,
        duration_hours=indoor_hrs,
        measured_indoor_pm25=sensor_val,
    )
    base_ode_pm = float(base_ode["predicted_indoor_pm25_ug_m3"])

    # Managed scenario: apply only source/ventilation controls grounded in HouseholdProfile parameters
    # (never fabricate purifier CADR if user has_air_purifier is False).
    ctrl_base = profile.model_copy(
        update={
            "burns_incense_or_coils": False,
            "has_kitchen_exhaust": True,
        }
    )
    cand_same = solve_mass_balance_scenario(
        outdoor_pm25=outdoor_pm25_for_ode,
        profile=ctrl_base,
        duration_hours=indoor_hrs,
        measured_indoor_pm25=sensor_val,
    )
    candidates: List[Tuple[float, str]] = [
        (float(cand_same["predicted_indoor_pm25_ug_m3"]), profile.window_type),
    ]
    if profile.window_type == "openable":
        ctrl_limited = ctrl_base.model_copy(update={"window_type": "limited"})
        cand_limited = solve_mass_balance_scenario(
            outdoor_pm25=outdoor_pm25_for_ode,
            profile=ctrl_limited,
            duration_hours=indoor_hrs,
            measured_indoor_pm25=sensor_val,
        )
        candidates.append((float(cand_limited["predicted_indoor_pm25_ug_m3"]), "limited"))

    managed_pm, best_window = min(candidates, key=lambda item: item[0])

    applied_controls: List[str] = []
    if profile.burns_incense_or_coils:
        applied_controls.append("pausing incense/coils")
    if not profile.has_kitchen_exhaust:
        applied_controls.append("using externally vented kitchen exhaust")
    if best_window != profile.window_type:
        applied_controls.append("limiting openable-window infiltration during elevated outdoor PM2.5")

    if has_sensor:
        base_pm = sensor_val
        base_source = "measured_indoor_sensor"
        base_note = (
            f"Current IoT indoor sensor reading ({sensor_val} ug/m3); "
            f"{indoor_hrs:.1f}h baseline ODE expectation under current setup is {base_ode_pm:.1f} ug/m3."
        )
    else:
        base_pm = base_ode_pm
        base_source = "modelled_indoor_ode"
        base_note = (
            f"Single-zone mass-balance ODE prediction over {indoor_hrs:.1f}h using user household profile "
            f"and {outdoor_source.replace('_', ' ')} outdoor PM2.5 ({outdoor_pm25_for_ode:.1f} ug/m3); not a sensor measurement."
        )

    controls_desc = ", ".join(applied_controls) if applied_controls else "maintaining existing source/exhaust controls"
    managed_note = (
        f"Single-zone ODE scenario over {indoor_hrs:.1f}h ({controls_desc}, "
        f"purifier={'retained user CADR' if profile.has_air_purifier else 'none assumed'}). "
        "Modelled estimate, not a measured indoor reading."
    )

    return {
        "baseline_pm25": base_pm,
        "baseline_source": base_source,
        "baseline_note": base_note,
        "managed_pm25": managed_pm,
        "managed_source": "modelled_indoor_ode",
        "managed_note": managed_note,
        "applied_controls": applied_controls,
    }


def _plan_for_member(
    member: FamilyMemberInput,
    aq: AirQualityOverview,
    profile: HouseholdProfile,
    hourly_map: Dict[int, float],
    measured_indoor_pm25: Optional[float],
) -> MemberRoutinePlan:
    outdoor_ref, outdoor_ref_source = _resolve_outdoor_reference(aq, hourly_map)
    c_pref = hourly_map.get(member.preferred_outdoor_hour, outdoor_ref)
    c_pref_source = (
        "cams_outdoor_forecast"
        if member.preferred_outdoor_hour in hourly_map
        else outdoor_ref_source
    )
    c_commute = hourly_map.get(9, outdoor_ref)
    c_commute_source = "cams_outdoor_forecast" if 9 in hourly_map else outdoor_ref_source

    best_hour = min(hourly_map, key=lambda h: hourly_map[h]) if hourly_map else None
    best_pm25 = hourly_map[best_hour] if best_hour is not None else None

    out_hrs = max(0.25, member.outdoor_duration_minutes / 60.0)
    commute_hrs = (member.commute_minutes_one_way * 2) / 60.0
    indoor_hrs = max(4.0, 16.0 - out_hrs - commute_hrs)

    indoor_scenarios = _estimate_indoor_scenarios(
        outdoor_pm25_for_ode=outdoor_ref,
        outdoor_source=outdoor_ref_source,
        profile=profile,
        indoor_hrs=indoor_hrs,
        measured_indoor_pm25=measured_indoor_pm25,
    )
    base_indoor_pm: Optional[float] = indoor_scenarios["baseline_pm25"]  # type: ignore[assignment]
    managed_indoor_pm: Optional[float] = indoor_scenarios["managed_pm25"]  # type: ignore[assignment]

    # Baseline schedule exposure
    base_slots: List[ExposureSlot] = [
        ExposureSlot(
            time_label=f"{member.preferred_outdoor_hour:02d}:00",
            activity=f"Outdoor activity ({member.outdoor_intensity})",
            environment="Outdoor",
            pm25_used=round(c_pref, 1) if c_pref is not None else None,
            duration_hours=round(out_hrs, 2),
            relative_exposure=(
                compute_slot_exposure(c_pref, out_hrs, member.outdoor_intensity, member.mask_type)
                if c_pref is not None
                else None
            ),
            pm25_source=c_pref_source,
            pm25_basis_note=(
                f"Outdoor PM2.5 from {c_pref_source.replace('_', ' ')}."
                if c_pref is not None
                else "Outdoor PM2.5 and hourly forecast are unavailable."
            ),
        ),
    ]
    if commute_hrs > 0:
        c_mult = COMMUTE_EXPOSURE_MULTIPLIER.get(member.commute_mode, 1.0)
        base_slots.append(
            ExposureSlot(
                time_label="09:00 & 18:30",
                activity=f"Commute ({member.commute_mode})",
                environment="Traffic corridor",
                pm25_used=round(c_commute * c_mult, 1) if c_commute is not None else None,
                duration_hours=round(commute_hrs, 2),
                relative_exposure=(
                    compute_slot_exposure(c_commute, commute_hrs, "light", member.mask_type, c_mult)
                    if c_commute is not None
                    else None
                ),
                pm25_source=c_commute_source,
                pm25_basis_note=(
                    f"Outdoor commute baseline ({c_commute_source.replace('_', ' ')}) x corridor factor ({c_mult:.2f})."
                    if c_commute is not None
                    else "Commute exposure unavailable: missing outdoor PM2.5."
                ),
            )
        )
    base_slots.append(
        ExposureSlot(
            time_label="Day / Night",
            activity="Indoors at home / school / office",
            environment="Indoor",
            pm25_used=base_indoor_pm,
            duration_hours=round(indoor_hrs, 2),
            relative_exposure=(
                compute_slot_exposure(base_indoor_pm, indoor_hrs, "rest", "none")
                if base_indoor_pm is not None
                else None
            ),
            pm25_source=str(indoor_scenarios["baseline_source"]),
            pm25_basis_note=str(indoor_scenarios["baseline_note"]),
        )
    )

    # Adjusted schedule (smart swap based on air quality & ODE indoor physics)
    adj_slots: List[ExposureSlot] = []
    recs: List[str] = []

    if c_pref is None:
        adj_slots.append(
            ExposureSlot(
                time_label=f"{member.preferred_outdoor_hour:02d}:00",
                activity=f"Outdoor activity ({member.outdoor_intensity})",
                environment="Outdoor",
                pm25_used=None,
                duration_hours=round(out_hrs, 2),
                relative_exposure=None,
                pm25_source="unavailable",
                pm25_basis_note="Outdoor PM2.5 unavailable; verify local air quality before strenuous outdoor activity.",
            )
        )
        recs.append("Live outdoor PM2.5 and hourly forecast are currently unavailable; check station readings before vigorous outdoor exercise.")
    elif c_pref >= 90:
        adj_outdoor_pm = managed_indoor_pm if managed_indoor_pm is not None else base_indoor_pm
        adj_outdoor_src = str(
            indoor_scenarios["managed_source"]
            if managed_indoor_pm is not None
            else indoor_scenarios["baseline_source"]
        )
        adj_slots.append(
            ExposureSlot(
                time_label=f"{member.preferred_outdoor_hour:02d}:00",
                activity="Shifted exercise / play indoors",
                environment="Indoor (protected)",
                pm25_used=round(adj_outdoor_pm, 1) if adj_outdoor_pm is not None else None,
                duration_hours=round(out_hrs, 2),
                relative_exposure=(
                    compute_slot_exposure(adj_outdoor_pm, out_hrs, "moderate", "none")
                    if adj_outdoor_pm is not None
                    else None
                ),
                pm25_source=adj_outdoor_src,
                pm25_basis_note=str(indoor_scenarios["managed_note"]),
            )
        )
        recs.append(
            f"Outdoor PM2.5 around {member.preferred_outdoor_hour:02d}:00 is high (~{c_pref:.0f} ug/m3); "
            "shift strenuous exercise indoors today."
        )
    elif best_hour is not None and best_pm25 is not None and c_pref > best_pm25 * 1.15:
        adj_slots.append(
            ExposureSlot(
                time_label=f"{best_hour:02d}:00",
                activity=f"Time-shifted outdoor activity ({member.outdoor_intensity})",
                environment="Outdoor (cleaner window)",
                pm25_used=round(best_pm25, 1),
                duration_hours=round(out_hrs, 2),
                relative_exposure=compute_slot_exposure(best_pm25, out_hrs, member.outdoor_intensity, member.mask_type),
                pm25_source="cams_outdoor_forecast",
                pm25_basis_note=f"Lowest hourly forecast window ({best_hour:02d}:00).",
            )
        )
        recs.append(
            f"Shift outdoor activity from {member.preferred_outdoor_hour:02d}:00 (~{c_pref:.0f} ug/m3) "
            f"to {best_hour:02d}:00 (~{best_pm25:.0f} ug/m3)."
        )
    else:
        adj_slots.append(base_slots[0])
        if best_hour is not None:
            recs.append(f"Current outdoor window ({member.preferred_outdoor_hour:02d}:00) is near the forecast daily low; keep exertion light-to-moderate.")
        else:
            recs.append(f"Hourly forecast comparison is unavailable; keep outdoor exertion at {member.preferred_outdoor_hour:02d}:00 light-to-moderate if PM2.5 ({c_pref:.0f} ug/m3) stays stable.")

    if commute_hrs > 0:
        better_mode = "metro" if member.commute_mode in ("car", "two_wheeler", "bus") else member.commute_mode
        better_mult = COMMUTE_EXPOSURE_MULTIPLIER.get(better_mode, 0.75)
        rec_mask = "n95" if (c_commute is not None and c_commute >= 90) else member.mask_type
        adj_slots.append(
            ExposureSlot(
                time_label="Off-peak / Metro",
                activity=f"Cleaner commute ({better_mode}{', N95' if rec_mask == 'n95' else ''})",
                environment="Transit / Low-exposure corridor",
                pm25_used=round(c_commute * better_mult, 1) if c_commute is not None else None,
                duration_hours=round(commute_hrs, 2),
                relative_exposure=(
                    compute_slot_exposure(c_commute, commute_hrs, "light", rec_mask, better_mult)
                    if c_commute is not None
                    else None
                ),
                pm25_source=c_commute_source,
                pm25_basis_note=(
                    f"Outdoor commute reference ({c_commute_source.replace('_', ' ')}) x {better_mode} factor ({better_mult:.2f})."
                    if c_commute is not None
                    else "Commute exposure unavailable: missing outdoor PM2.5."
                ),
            )
        )
        if member.commute_mode in ("car", "two_wheeler"):
            recs.append(f"Swap solo {member.commute_mode.replace('_', ' ')} for Metro/public transit or less-congested corridor to cut both exposure and tailpipe emissions.")
        if c_commute is not None and c_commute >= 90:
            recs.append("Wear a well-fitted N95 mask during high-traffic street segments (surgical/cloth masks block limited PM2.5).")

    adj_slots.append(
        ExposureSlot(
            time_label="Day / Night",
            activity="Indoors with ODE-modeled source & ventilation control",
            environment="Indoor (managed)",
            pm25_used=managed_indoor_pm,
            duration_hours=round(indoor_hrs, 2),
            relative_exposure=(
                compute_slot_exposure(managed_indoor_pm, indoor_hrs, "rest", "none")
                if managed_indoor_pm is not None
                else None
            ),
            pm25_source=str(indoor_scenarios["managed_source"]),
            pm25_basis_note=str(indoor_scenarios["managed_note"]),
        )
    )

    if member.role == FamilyRole.SCHOOL_CHILD:
        recs.append("Coordinate with school on moving morning assembly/PE indoors whenever local PM2.5 exceeds 90 ug/m3.")
    elif member.role == FamilyRole.WFH_ADULT:
        recs.append("Manage indoor sources (kitchen exhaust on during cooking, pause incense, damp-mop dust) and ventilate only in the clean midday window.")

    all_base_valid = all(s.relative_exposure is not None for s in base_slots)
    all_adj_valid = all(s.relative_exposure is not None for s in adj_slots)
    base_total: Optional[float] = sum_exposure(base_slots) if all_base_valid else None
    adj_total: Optional[float] = sum_exposure(adj_slots) if all_adj_valid else None
    pct_red = (
        round(((base_total - adj_total) / base_total) * 100.0, 1)
        if base_total is not None and adj_total is not None and base_total > 0
        else None
    )

    availability_note: Optional[str] = None
    if not all_base_valid or not all_adj_valid:
        availability_note = "Complete relative exposure totals are unavailable because required outdoor PM2.5 data is missing."
        headline = "Exposure reduction unavailable: outdoor PM2.5 and hourly forecast inputs are missing."
    elif pct_red is not None and pct_red > 0:
        headline = f"Estimated {pct_red:.0f}% lower daily relative exposure ({base_total:.0f} -> {adj_total:.0f} ug-hr/m3 equiv.)"
    else:
        headline = "Maintain baseline precautions and monitor hourly updates."

    return MemberRoutinePlan(
        member_name=member.name,
        role=member.role.value,
        baseline_exposure=base_total,
        adjusted_exposure=adj_total,
        estimated_reduction_pct=pct_red,
        headline=headline,
        recommendations=recs,
        schedule_slots=adj_slots,
        data_availability_note=availability_note,
    )


def generate_clean_air_action_plan(
    aq: AirQualityOverview,
    profile: HouseholdProfile,
    measured_indoor_pm25: Optional[float] = None,
) -> CleanAirActionPlan:
    """Central orchestration generating the Personalized Daily Clean Air Action Plan."""
    hourly_map = _hourly_pm25_lookup(aq)
    outdoor_ref, outdoor_ref_source = _resolve_outdoor_reference(aq, hourly_map)
    indoor = assess_indoor_air(aq.pollutants.pm25, aq.hourly_forecast, profile, measured_indoor_pm25)
    if outdoor_ref is None:
        indoor.sensor_note = (
            f"Outdoor PM2.5 is unavailable; routine exposure calculations do not assume default outdoor PM2.5. "
            f"{indoor.sensor_note}"
        )

    members = profile.members or default_mumbai_family().members
    member_plans = [
        _plan_for_member(m, aq, profile, hourly_map, measured_indoor_pm25) for m in members
    ]

    catalog = build_sustainable_catalog(profile, aq.city_id)
    tier_order = {"free": 0, "low": 1, "medium": 2, "high": 3}
    user_cap = tier_order.get(profile.budget_tier.value, 1)
    feasible = [item for item in catalog if tier_order.get(item.budget_tier.value, 3) <= user_cap]
    top_priority = (feasible or catalog)[:4]

    if measured_indoor_pm25 is not None and math.isfinite(measured_indoor_pm25):
        indoor_origin = "live IoT indoor sensor baseline + single-zone mass-balance ODE scenario projections"
    elif outdoor_ref is not None:
        indoor_origin = "single-zone mass-balance ODE model (no indoor sensor connected; household parameters assumed from profile)"
    else:
        indoor_origin = "unavailable (missing outdoor PM2.5 and indoor sensor inputs)"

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
        routine_methodology_note=(
            f"Outdoor reference: {outdoor_ref_source.replace('_', ' ')}. "
            f"Indoor basis: {indoor_origin}. "
            "Managed indoor concentrations are solved via the single-zone mass-balance ODE using household source/ventilation controls "
            "(no constant percentage reduction factor or unowned air purifier assumed)."
        ),
    )
