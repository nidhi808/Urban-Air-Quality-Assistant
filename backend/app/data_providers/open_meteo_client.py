"""Open-Meteo Air Quality (CAMS) and Weather API client (no API key required)."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from app.cache import cache_get, cache_set
from app.data_providers.validator import IST, validate_pollutants
from app.engines.naqi import compute_cpcb_naqi, compute_sub_index, naqi_category
from app.http_pool import get_http_client
from app.schemas import HourlyForecastPoint, PollutantSet, WeatherSnapshot


def assess_inversion_risk(
    wind_speed_kmh: Optional[float],
    humidity_pct: Optional[float],
    temp_c: Optional[float],
    hour: int,
) -> str:
    if wind_speed_kmh is None:
        return "moderate"
    is_cool_window = (hour <= 9 or hour >= 20) and (temp_c is None or temp_c <= 24.0)
    if wind_speed_kmh < 6.5 and (is_cool_window or (humidity_pct is not None and humidity_pct >= 65)):
        return "high"
    if wind_speed_kmh < 12.0:
        return "moderate"
    return "low"


async def fetch_open_meteo_context(
    latitude: float,
    longitude: float,
) -> Tuple[Optional[PollutantSet], WeatherSnapshot, List[HourlyForecastPoint], List[str]]:
    """Fetch hourly CAMS air-quality estimates/forecasts and meteorological data."""
    flags: List[str] = []
    aq_url = "https://air-quality-api.open-meteo.com/v1/air-quality"
    wx_url = "https://api.open-meteo.com/v1/forecast"

    aq_params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide,ozone",
        "timezone": "Asia/Kolkata",
        "past_days": 1,
        "forecast_days": 2,
    }
    wx_params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": (
            "temperature_2m,relative_humidity_2m,wind_speed_10m,"
            "wind_direction_10m,precipitation,cloud_cover,surface_pressure"
        ),
        "timezone": "Asia/Kolkata",
        "past_days": 1,
        "forecast_days": 2,
    }

    client = get_http_client()
    aq_resp, wx_resp = await asyncio.gather(
        client.get(aq_url, params=aq_params),
        client.get(wx_url, params=wx_params),
    )
    aq_resp.raise_for_status()
    wx_resp.raise_for_status()
    aq_data = aq_resp.json().get("hourly", {})
    wx_data = wx_resp.json().get("hourly", {})

    times: List[str] = aq_data.get("time", [])
    wx_times: List[str] = wx_data.get("time", [])
    wx_by_time: Dict[str, int] = {t: idx for idx, t in enumerate(wx_times)}

    now_ist = datetime.now(IST)
    current_hour_str = now_ist.strftime("%Y-%m-%dT%H:00")

    current_idx = 0
    for i, t in enumerate(times):
        if t <= current_hour_str:
            current_idx = i

    def _get(arr_map: dict, key: str, idx: int) -> Optional[float]:
        arr = arr_map.get(key)
        if not arr or idx >= len(arr):
            return None
        return arr[idx]

    # Open-Meteo reports CO in ug/m3 -> convert to mg/m3 for CPCB alignment
    raw_co_ug = _get(aq_data, "carbon_monoxide", current_idx)
    current_raw_pollutants = {
        "pm25": _get(aq_data, "pm2_5", current_idx),
        "pm10": _get(aq_data, "pm10", current_idx),
        "no2": _get(aq_data, "nitrogen_dioxide", current_idx),
        "so2": _get(aq_data, "sulphur_dioxide", current_idx),
        "co": (raw_co_ug / 1000.0) if raw_co_ug is not None else None,
        "o3": _get(aq_data, "ozone", current_idx),
    }
    cams_pollutants, p_flags = validate_pollutants(current_raw_pollutants)
    flags.extend(p_flags)

    wx_idx = wx_by_time.get(times[current_idx], current_idx) if times else 0
    wind = _get(wx_data, "wind_speed_10m", wx_idx)
    rh = _get(wx_data, "relative_humidity_2m", wx_idx)
    temp = _get(wx_data, "temperature_2m", wx_idx)

    weather = WeatherSnapshot(
        temperature_c=temp,
        relative_humidity_pct=rh,
        wind_speed_kmh=wind,
        wind_direction_deg=_get(wx_data, "wind_direction_10m", wx_idx),
        precipitation_mm=_get(wx_data, "precipitation", wx_idx),
        cloud_cover_pct=_get(wx_data, "cloud_cover", wx_idx),
        surface_pressure_hpa=_get(wx_data, "surface_pressure", wx_idx),
        inversion_risk=assess_inversion_risk(wind, rh, temp, now_ist.hour),
        timestamp_ist=times[current_idx] if times else now_ist.isoformat(),
    )

    # Build 24h past + 24h upcoming hourly trajectory for charts, ML lags, and routine windows
    start_idx = max(0, current_idx - 24)
    end_idx = min(len(times), current_idx + 25)
    hourly_points: List[HourlyForecastPoint] = []
    for i in range(start_idx, end_idx):
        ts = times[i]
        w_i = wx_by_time.get(ts, i)
        pm25_val = _get(aq_data, "pm2_5", i)
        pm10_val = _get(aq_data, "pm10", i)
        no2_val = _get(aq_data, "nitrogen_dioxide", i)
        so2_val = _get(aq_data, "sulphur_dioxide", i)
        o3_val = _get(aq_data, "ozone", i)
        co_ug = _get(aq_data, "carbon_monoxide", i)

        naqi_val, naqi_cat, _, _, _ = compute_cpcb_naqi(
            {
                "pm25": pm25_val,
                "pm10": pm10_val,
                "no2": no2_val,
                "so2": so2_val,
                "o3": o3_val,
                "co": (co_ug / 1000.0) if co_ug is not None else None,
            },
            enforce_min_pollutants=True,
        )
        hourly_points.append(
            HourlyForecastPoint(
                timestamp_ist=ts,
                hour_label=ts[-5:],
                pm25=round(pm25_val, 1) if pm25_val is not None else None,
                pm10=round(pm10_val, 1) if pm10_val is not None else None,
                no2=round(no2_val, 1) if no2_val is not None else None,
                naqi_estimate=naqi_val,
                naqi_category=naqi_cat,
                temperature_c=_get(wx_data, "temperature_2m", w_i),
                relative_humidity_pct=_get(wx_data, "relative_humidity_2m", w_i),
                wind_speed_kmh=_get(wx_data, "wind_speed_10m", w_i),
                surface_pressure_hpa=_get(wx_data, "surface_pressure", w_i),
                precipitation_mm=_get(wx_data, "precipitation", w_i),
                source="open_meteo_cams",
            )
        )

    return cams_pollutants, weather, hourly_points, flags


async def fetch_open_meteo_history(
    latitude: float,
    longitude: float,
    days: int = 1,
) -> Dict[str, object]:
    """Fetch 24h / 7d / 30d historical CAMS air quality series with Min/Max stats."""
    cache_key = f"aq:hist:{round(latitude, 2)}:{round(longitude, 2)}:{days}"
    cached = await cache_get(cache_key)
    if cached:
        return json.loads(cached)

    client = get_http_client()
    resp = await client.get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide,ozone",
            "timezone": "Asia/Kolkata",
            "past_days": days,
            "forecast_days": 0,
        },
    )
    resp.raise_for_status()
    hourly = resp.json().get("hourly", {})
    times = hourly.get("time", [])

    def _val(key: str, idx: int) -> Optional[float]:
        arr = hourly.get(key)
        if not arr or idx >= len(arr):
            return None
        return arr[idx]

    raw_points = []
    now_str = datetime.now(IST).strftime("%Y-%m-%dT%H:00")
    for i, ts in enumerate(times):
        if ts > now_str:
            continue
        pm25 = _val("pm2_5", i)
        pm10 = _val("pm10", i)
        if pm25 is None and pm10 is None:
            continue
        co_ug = _val("carbon_monoxide", i)
        naqi_val, _, _, _, _ = compute_cpcb_naqi(
            {
                "pm25": pm25,
                "pm10": pm10,
                "no2": _val("nitrogen_dioxide", i),
                "so2": _val("sulphur_dioxide", i),
                "o3": _val("ozone", i),
                "co": (co_ug / 1000.0) if co_ug is not None else None,
            },
            enforce_min_pollutants=False,
        )
        raw_points.append({"ts": ts, "pm25": pm25, "pm10": pm10, "naqi": naqi_val})

    points = []
    if days == 1:
        for p in raw_points[-24:]:
            points.append({
                "label": p["ts"][-5:],
                "full_time": p["ts"].replace("T", " ") + " IST",
                "pm25": round(p["pm25"], 1) if p["pm25"] is not None else None,
                "pm10": round(p["pm10"], 1) if p["pm10"] is not None else None,
                "naqi": p["naqi"],
            })
    elif days <= 7:
        step = 3
        for idx in range(0, len(raw_points), step):
            chunk = raw_points[idx : idx + step]
            pms = [c["pm25"] for c in chunk if c["pm25"] is not None]
            p10s = [c["pm10"] for c in chunk if c["pm10"] is not None]
            naqis = [c["naqi"] for c in chunk if c["naqi"] is not None]
            ts = chunk[-1]["ts"]
            points.append({
                "label": f"{ts[5:10]} {ts[11:16]}",
                "full_time": ts.replace("T", " ") + " IST",
                "pm25": round(sum(pms) / len(pms), 1) if pms else None,
                "pm10": round(sum(p10s) / len(p10s), 1) if p10s else None,
                "naqi": round(sum(naqis) / len(naqis)) if naqis else None,
            })
    else:
        by_day: Dict[str, list] = defaultdict(list)
        for p in raw_points:
            by_day[p["ts"][:10]].append(p)
        for day, chunk in sorted(by_day.items()):
            pms = [c["pm25"] for c in chunk if c["pm25"] is not None]
            p10s = [c["pm10"] for c in chunk if c["pm10"] is not None]
            naqis = [c["naqi"] for c in chunk if c["naqi"] is not None]
            points.append({
                "label": day[5:],
                "full_time": day,
                "pm25": round(sum(pms) / len(pms), 1) if pms else None,
                "pm10": round(sum(p10s) / len(p10s), 1) if p10s else None,
                "naqi": round(sum(naqis) / len(naqis)) if naqis else None,
            })

    valid_naqi = [p for p in points if p.get("naqi") is not None]
    min_pt = min(valid_naqi, key=lambda x: x["naqi"]) if valid_naqi else None
    max_pt = max(valid_naqi, key=lambda x: x["naqi"]) if valid_naqi else None

    payload = {
        "days": days,
        "source": "Open-Meteo CAMS Historical Archive",
        "points": points,
        "min_point": min_pt,
        "max_point": max_pt,
    }
    await cache_set(cache_key, json.dumps(payload), ttl_seconds=1800)
    return payload


MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _band_hex(naqi_val: int) -> str:
    if naqi_val <= 50:
        return "#10b981"
    if naqi_val <= 100:
        return "#84cc16"
    if naqi_val <= 200:
        return "#f59e0b"
    if naqi_val <= 300:
        return "#ef4444"
    return "#b91c1c"


async def fetch_open_meteo_monthly_trends(
    latitude: float,
    longitude: float,
) -> Dict[str, object]:
    """Compute 2023–2026 monthly & annual CAMS PM2.5/NAQI trends."""
    cache_key = f"aq:monthly:{round(latitude, 2)}:{round(longitude, 2)}"
    cached = await cache_get(cache_key)
    if cached:
        return json.loads(cached)

    end_date = (datetime.now(IST).date() - timedelta(days=1)).isoformat()
    client = get_http_client()
    resp = await client.get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "pm2_5",
            "start_date": "2023-01-01",
            "end_date": end_date,
            "timezone": "Asia/Kolkata",
        },
        timeout=20.0,
    )
    resp.raise_for_status()
    hourly = resp.json().get("hourly", {})
    times = hourly.get("time", [])
    pms = hourly.get("pm2_5", [])

    by_ym: Dict[Tuple[int, int], list] = defaultdict(list)
    current_yr = datetime.now(IST).year
    ytd_months: set[int] = set()
    for ts, val in zip(times, pms):
        if val is None:
            continue
        yr = int(ts[:4])
        mo = int(ts[5:7])
        by_ym[(yr, mo)].append(float(val))
        if yr == current_yr:
            ytd_months.add(mo)

    max_ytd_month = max(ytd_months) if ytd_months else datetime.now(IST).month
    window_label = f"Jan–{MONTH_NAMES[max_ytd_month]}" if max_ytd_month > 1 else "Jan"

    by_year_matched: Dict[int, list] = defaultdict(list)
    for (yr, mo), vals in by_ym.items():
        if mo <= max_ytd_month:
            by_year_matched[yr].extend(vals)

    monthly_bars = []
    for (yr, mo), vals in sorted(by_ym.items()):
        avg_pm = round(sum(vals) / len(vals), 1)
        naqi_est = compute_sub_index("pm25", avg_pm) or 0
        monthly_bars.append({
            "year": yr,
            "month": mo,
            "label": f"{MONTH_NAMES[mo]} {yr}",
            "short_label": f"{MONTH_NAMES[mo]} '{str(yr)[2:]}",
            "pm25": avg_pm,
            "naqi": naqi_est,
            "category": naqi_category(naqi_est),
            "color": _band_hex(naqi_est),
        })

    annual_summary = []
    prev_naqi = None
    for yr, vals in sorted(by_year_matched.items()):
        avg_pm = round(sum(vals) / len(vals), 1)
        naqi_est = compute_sub_index("pm25", avg_pm) or 0
        yoy = round(((naqi_est - prev_naqi) / prev_naqi) * 100.0, 1) if prev_naqi else None
        prev_naqi = naqi_est
        annual_summary.append({
            "year": yr,
            "label": f"{yr} YTD" if yr == current_yr and max_ytd_month < 12 else str(yr),
            "period_label": window_label,
            "pm25": avg_pm,
            "naqi": naqi_est,
            "color": _band_hex(naqi_est),
            "yoy_change_pct": yoy,
        })

    most_polluted = max(monthly_bars, key=lambda x: x["naqi"]) if monthly_bars else None
    least_polluted = min(monthly_bars, key=lambda x: x["naqi"]) if monthly_bars else None
    overall_pct = None
    if len(annual_summary) >= 2 and annual_summary[0]["naqi"] > 0:
        overall_pct = round(
            ((annual_summary[-1]["naqi"] - annual_summary[0]["naqi"]) / annual_summary[0]["naqi"]) * 100.0, 1
        )

    payload = {
        "source": "Open-Meteo CAMS Atmospheric Reanalysis Archive (2023–2026, modeled grid — not physical CPCB sensors)",
        "comparison_window": f"{window_label} matched across all years",
        "monthly_bars": monthly_bars,
        "annual_summary": annual_summary,
        "most_polluted": most_polluted,
        "least_polluted": least_polluted,
        "overall_change_pct": overall_pct,
    }
    await cache_set(cache_key, json.dumps(payload), ttl_seconds=21600)
    return payload
