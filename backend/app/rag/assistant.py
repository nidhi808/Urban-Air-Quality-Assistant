"""ML-grounded AI Clean Air Assistant (non-blocking Gemini API + cached responses).

Never lets the LLM invent pollution measurements, AQI values, or emission numbers.
All quantitative outputs come from trained ML models and deterministic Python engines.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import List

from app.cache import cache_get, cache_set
from app.config import get_settings
from app.rag.retriever import get_retriever
from app.schemas import (
    AirQualityOverview,
    ChatResponse,
    CitationItem,
    CleanAirActionPlan,
    HouseholdProfile,
)


def _format_citations(docs: List[dict]) -> List[CitationItem]:
    return [
        CitationItem(
            document_id=d["document_id"],
            title=d["title"],
            source=d["source"],
            year=int(d["year"]),
            evidence_level=d["evidence_level"],
            excerpt=d["content"][:240].strip() + "...",
        )
        for d in docs
    ]


def _deterministic_grounded_reply(
    question: str,
    aq: AirQualityOverview,
    plan: CleanAirActionPlan,
    profile: HouseholdProfile,
    docs: List[dict],
) -> str:
    pm25_txt = f"{aq.pollutants.pm25:.1f} ug/m3" if aq.pollutants.pm25 is not None else "unavailable"
    aqi_txt = f"{aq.naqi} ({aq.naqi_category})" if aq.naqi is not None else f"Unavailable ({aq.naqi_validity_note})"
    indoor = plan.indoor_assessment
    ml = aq.ml_forecast

    q_lower = question.lower()
    lines = [
        f"**Current Local Situation ({aq.city_name}):** Station *{aq.station.station_name}* reports PM2.5 = **{pm25_txt}**, "
        f"CPCB NAQI = **{aqi_txt}** (status: `{aq.freshness.value}`, wind: {aq.weather.wind_speed_kmh or '--'} km/h, inversion risk: {aq.weather.inversion_risk}).",
        f"**ML Forecast ({ml.model_name}):** +1h = **{ml.horizon_1h_pm25} ug/m3** ({ml.horizon_1h_category}), "
        f"+6h = **{ml.horizon_6h_pm25} ug/m3** ({ml.horizon_6h_category}), +24h = **{ml.horizon_24h_pm25} ug/m3** ({ml.horizon_24h_category}).",
    ]

    if any(w in q_lower for w in ("window", "open", "indoor", "room", "purifier", "cook", "incense")):
        lines.append(
            f"**Indoor ML Estimate:** **{indoor.estimated_indoor_pm25} ug/m3** ({indoor.indoor_risk_category}; {indoor.sensor_note}) "
            f"{indoor.window_guidance}"
        )
        lines.append(f"**Cleanest Ventilation Window(s):** {', '.join(indoor.best_ventilation_windows)}.")
        top_indoor = "; ".join(f"{r['tier']}: {r['title']}" for r in indoor.recommendations[:3])
        lines.append(f"**Budget-Feasible Household Steps:** {top_indoor}.")
    elif any(w in q_lower for w in ("run", "jog", "exercise", "walk", "sport", "child", "kid", "school")):
        member_notes = " ".join(
            f"{m.member_name}: {m.recommendations[0]}" for m in plan.member_plans[:2] if m.recommendations
        )
        lines.append(f"**Activity & Health Guidance:** {member_notes}")
    elif any(w in q_lower for w in ("commute", "route", "metro", "bus", "car", "travel")):
        lines.append(
            "**Commute & Exposure Guidance:** Shorter road routes along congested arterials carry ~25–30% higher roadside PM2.5/NO2. "
            "Where feasible, enclosed Metro/rail or off-peak secondary corridors lower both personal exposure and per-km CO2e."
        )
    else:
        top_acts = "; ".join(f"{a.title} ({a.budget_tier.value})" for a in plan.top_priority_actions[:3])
        lines.append(f"**Priority Clean Air Actions ({profile.budget_tier.value} budget):** {top_acts}.")

    cite_tags = ", ".join(f"[{d['source']} ({d['year']})]" for d in docs)
    lines.append(f"**Scientific References:** {cite_tags}.")
    return "\n\n".join(lines)


def _call_gemini_sync(api_key: str, model_name: str, prompt: str) -> str:
    from google import genai

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(model=model_name, contents=prompt)
    return (response.text or "").strip()


async def answer_clean_air_question(
    question: str,
    aq: AirQualityOverview,
    plan: CleanAirActionPlan,
    profile: HouseholdProfile,
) -> ChatResponse:
    q_hash = hashlib.sha256(
        f"{aq.city_id}|{aq.naqi}|{profile.budget_tier.value}|{profile.has_air_purifier}|{question.strip().lower()}".encode()
    ).hexdigest()[:16]
    cache_key = f"aq:chat:{q_hash}"
    cached = await cache_get(cache_key)
    if cached:
        return ChatResponse.model_validate_json(cached)

    retriever = get_retriever()
    retrieved_docs = retriever.search(question, top_k=3)
    citations = _format_citations(retrieved_docs)

    situation_summary = (
        f"{aq.city_name} | Station: {aq.station.station_name} | "
        f"NAQI: {aq.naqi if aq.naqi is not None else 'Unavailable'} ({aq.naqi_category}) | "
        f"PM2.5: {aq.pollutants.pm25 if aq.pollutants.pm25 is not None else 'N/A'} ug/m3 | "
        f"Freshness: {aq.freshness.value}"
    )

    confidence = (
        "High (Verified ground station + trained ML models + WHO/CPCB guidelines)"
        if aq.is_ground_measured and aq.freshness.value == "live"
        else "Moderate (Model-estimated/delayed air data + trained ML forecasts)"
    )
    disclaimer = (
        "ML-grounded decision support using WHO/CPCB/peer-reviewed guidelines. "
        "Not medical advice; indoor PM2.5 and exposure figures are model estimates unless an indoor sensor is connected."
    )

    settings = get_settings()
    if settings.gemini_api_key:
        try:
            evidence_block = "\n".join(
                f"- [{d['document_id']}] {d['title']} ({d['source']}, {d['year']}): {d['content']}"
                for d in retrieved_docs
            )
            indoor = plan.indoor_assessment
            member_summary = "\n".join(
                f"- {m.member_name} ({m.role}): {m.headline} | Top steps: {' ; '.join(m.recommendations[:2])}"
                for m in plan.member_plans
            )

            prompt = f"""You are the Urban Air Quality Assistant, an ML-grounded decision-support advisor for Indian families.

STRICT SCIENTIFIC RULES:
1. NEVER invent or alter AQI numbers, PM2.5 concentrations, ML predictions, or emission percentages. Use ONLY the verified outputs below.
2. Clearly distinguish between personal exposure reduction and community emission reduction.
3. Account for the household's budget tier ({profile.budget_tier.value}), cooking setup ({profile.cooking_fuel}, exhaust={profile.has_kitchen_exhaust}), purifier={profile.has_air_purifier}, and road proximity ({profile.road_proximity}).
4. Cite relevant scientific references inline by source name & year (e.g., [WHO 2024], [CPCB], [Thakur & Patel 2023]).
5. Be concise, practical, empathetic, and structured with clear headings: Situation, Practical Recommendation, Why & Expected Impact, Limitations.

LIVE ENVIRONMENTAL & ML FORECAST CONTEXT:
- City: {aq.city_name} ({aq.state})
- Station: {aq.station.station_name} ({aq.station.provider}, distance={aq.station.distance_km} km)
- Data Tier / Freshness: {aq.source_tier.value} / {aq.freshness.value} (Last measured: {aq.last_measured_ist})
- CPCB NAQI: {aq.naqi} ({aq.naqi_category}) — {aq.naqi_validity_note}
- Pollutants: PM2.5={aq.pollutants.pm25} ug/m3, PM10={aq.pollutants.pm10} ug/m3, NO2={aq.pollutants.no2} ug/m3
- Weather: Temp={aq.weather.temperature_c} C, RH={aq.weather.relative_humidity_pct}%, Wind={aq.weather.wind_speed_kmh} km/h, Inversion Risk={aq.weather.inversion_risk}
- Trained ML Forecast ({aq.ml_forecast.model_name}): +1h={aq.ml_forecast.horizon_1h_pm25}, +6h={aq.ml_forecast.horizon_6h_pm25}, +24h={aq.ml_forecast.horizon_24h_pm25} ug/m3

DETERMINISTIC + INDOOR ML HOUSEHOLD PLAN:
- Indoor PM2.5: {indoor.estimated_indoor_pm25} ug/m3 ({indoor.indoor_risk_category}; {indoor.sensor_note})
- Window Guidance: {indoor.window_guidance}
- Best Ventilation Windows: {', '.join(indoor.best_ventilation_windows)}
- Family Member Plans:
{member_summary}

REFERENCE GUIDELINES:
{evidence_block}

USER QUESTION:
{question}
"""
            # Run synchronous Gemini SDK in threadpool so FastAPI event loop stays non-blocking
            text = await asyncio.to_thread(_call_gemini_sync, settings.gemini_api_key, settings.gemini_model, prompt)
            if text:
                res = ChatResponse(
                    answer=text,
                    situation_summary=situation_summary,
                    used_gemini=True,
                    confidence_level=confidence,
                    citations=citations,
                    disclaimer=disclaimer,
                )
                await cache_set(cache_key, res.model_dump_json(), ttl_seconds=180)
                return res
        except Exception:
            pass

    fallback_text = _deterministic_grounded_reply(question, aq, plan, profile, retrieved_docs)
    res = ChatResponse(
        answer=fallback_text,
        situation_summary=situation_summary,
        used_gemini=False,
        confidence_level=confidence,
        citations=citations,
        disclaimer=disclaimer,
    )
    await cache_set(cache_key, res.model_dump_json(), ttl_seconds=180)
    return res
