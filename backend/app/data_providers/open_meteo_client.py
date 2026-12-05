"""Open-Meteo Air Quality (CAMS) and Weather API client (no API key required)."""

from __future__ import annotations

import asyncio
import calendar
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from app.cache import cache_get, cache_set
from app.data_providers.validator import IST, validate_pollutants
from app.engines.naqi import compute_cpcb_naqi, compute_cpcb_naqi_detailed, compute_sub_index, naqi_category
from app.http_pool import get_http_client
from app.schemas import HourlyForecastPoint, PollutantSet, WeatherSnapshot


def _rolling_mean_at(
    arr: Optional[list],
    idx: int,
    window_hours: int,
    min_hours: int,
    scale: float = 1.0,
) -> Optional[float]:
    """Compute trailing causal rolling mean over [idx - window_hours + 1, idx]."""
    if not arr or idx < 0 or idx >= len(arr):
        return None
    start = max(0, idx - window_hours + 1)
    vals: List[float] = []
    for pos in range(start, idx + 1):
        raw = arr[pos]
        if raw is None:
            continue
        try:
            num = float(raw) * scale
        except (TypeError, ValueError):
            continue
        if math.isfinite(num) and num >= 0.0:
            vals.append(num)
    if len(vals) < min_hours:
        return None
    return sum(vals) / len(vals)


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
        "past_days": 2,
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

    # Open-Meteo reports CO in ug/m3 -> convert to mg/m3. Compute CPCB-aligned rolling means where coverage >= min_hours.
    pm25_arr = aq_data.get("pm2_5")
    pm10_arr = aq_data.get("pm10")
    no2_arr = aq_data.get("nitrogen_dioxide")
    so2_arr = aq_data.get("sulphur_dioxide")
    o3_arr = aq_data.get("ozone")
    co_arr = aq_data.get("carbon_monoxide")

    cams_avg_windows: Dict[str, str] = {}
    cams_prov: Dict[str, Dict[str, object]] = {}
    current_raw_pollutants: Dict[str, Optional[float]] = {}
    spot_pm25 = _get(aq_data, "pm2_5", current_idx)
    spot_pm10 = _get(aq_data, "pm10", current_idx)

    rolling_specs = (
        ("pm25", pm25_arr, 24, 16, 1.0, "ug/m3", "24h_avg"),
        ("pm10", pm10_arr, 24, 16, 1.0, "ug/m3", "24h_avg"),
        ("no2", no2_arr, 24, 16, 1.0, "ug/m3", "24h_avg"),
        ("so2", so2_arr, 24, 16, 1.0, "ug/m3", "24h_avg"),
        ("co", co_arr, 8, 6, 0.001, "mg/m3", "8h_avg"),
        ("o3", o3_arr, 8, 6, 1.0, "ug/m3", "8h_avg"),
    )
    for k, arr, win_h, min_h, scale, tgt_unit, req_tag in rolling_specs:
        roll_v = _rolling_mean_at(arr, current_idx, win_h, min_h, scale=scale)
        raw_cur = _get(
            aq_data,
            {"pm25": "pm2_5", "pm10": "pm10", "no2": "nitrogen_dioxide", "so2": "sulphur_dioxide", "co": "carbon_monoxide", "o3": "ozone"}[k],
            current_idx,
        )
        cur_conv = (raw_cur * scale) if raw_cur is not None else None
        if roll_v is not None:
            current_raw_pollutants[k] = roll_v
            cams_avg_windows[k] = req_tag
            cams_prov[k] = {
                "raw_value": raw_cur,
                "raw_unit": "ug/m3",
                "converted_value": round(roll_v, 4 if k == "co" else 2),
                "target_unit": tgt_unit,
                "conversion_method": "ug/m3 -> mg/m3 (/ 1000)" if k == "co" else "native ug/m3",
                "averaging_window": req_tag,
                "timestamp_ist": times[current_idx] if times else None,
                "status": "valid",
            }
        else:
            current_raw_pollutants[k] = None
            cams_avg_windows[k] = "insufficient_window" if cur_conv is not None else "missing"
            cams_prov[k] = {
                "raw_value": raw_cur,
                "raw_unit": "ug/m3",
                "converted_value": None,
                "target_unit": tgt_unit,
                "averaging_window": cams_avg_windows[k],
                "timestamp_ist": times[current_idx] if times else None,
                "status": cams_avg_windows[k],
            }

    cams_pollutants, p_flags = validate_pollutants(current_raw_pollutants)
    cams_pollutants = cams_pollutants.model_copy(
        update={
            "spot_pm25": round(spot_pm25, 2) if spot_pm25 is not None else None,
            "spot_pm10": round(spot_pm10, 2) if spot_pm10 is not None else None,
            "averaging_windows": cams_avg_windows,
            "pollutant_provenance": cams_prov,
        }
    )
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

        # Compute hourly NAQI estimate strictly using 24h PM/NO2/SO2 and 8h CO/O3 rolling windows
        naqi_inputs = {
            "pm25": _rolling_mean_at(pm25_arr, i, 24, 16, 1.0),
            "pm10": _rolling_mean_at(pm10_arr, i, 24, 16, 1.0),
            "no2": _rolling_mean_at(no2_arr, i, 24, 16, 1.0),
            "so2": _rolling_mean_at(so2_arr, i, 24, 16, 1.0),
            "co": _rolling_mean_at(co_arr, i, 8, 6, 0.001),
            "o3": _rolling_mean_at(o3_arr, i, 8, 6, 1.0),
        }
        naqi_val, naqi_cat, _, _, _ = compute_cpcb_naqi(naqi_inputs, enforce_min_pollutants=True)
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


def build_open_meteo_history_payload(
    hourly: Dict[str, list],
    days: int = 1,
    *,
    now_str: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_name: Optional[str] = None,
) -> Dict[str, object]:
    """Build historical chart series with 8h rolling CO/O3 averages and explicit IST date metadata."""
    times = hourly.get("time", [])
    eff_now = now_str or datetime.now(IST).strftime("%Y-%m-%dT%H:00")

    def _val(key: str, idx: int) -> Optional[float]:
        arr = hourly.get(key)
        if not arr or idx >= len(arr):
            return None
        return arr[idx]

    pm25_arr = hourly.get("pm2_5")
    pm10_arr = hourly.get("pm10")
    no2_arr = hourly.get("nitrogen_dioxide")
    so2_arr = hourly.get("sulphur_dioxide")
    o3_arr = hourly.get("ozone")
    co_arr = hourly.get("carbon_monoxide")

    # Determine end date cutoff from available non-future points so 24h returns trailing 24 valid hours
    all_raw_points = []
    for i, ts in enumerate(times):
        if ts > eff_now:
            continue
        pm25 = _val("pm2_5", i)
        pm10 = _val("pm10", i)
        if pm25 is None and pm10 is None:
            continue
        # Strictly apply 8-hour rolling averages (>=6/8h) for CO and O3 before CPCB breakpoints!
        # Never apply an 8h breakpoint to a single hourly observation.
        o3_8h = _rolling_mean_at(o3_arr, i, 8, 6, scale=1.0)
        co_8h = _rolling_mean_at(co_arr, i, 8, 6, scale=0.001)

        naqi_inputs: Dict[str, Optional[float]] = {
            "pm25": pm25,
            "pm10": pm10,
            "no2": _val("nitrogen_dioxide", i),
            "so2": _val("sulphur_dioxide", i),
        }
        avg_win_hist = {
            "pm25": "1h_model_reanalysis",
            "pm10": "1h_model_reanalysis",
            "no2": "1h_model_reanalysis",
            "so2": "1h_model_reanalysis",
        }
        if o3_8h is not None:
            naqi_inputs["o3"] = o3_8h
            avg_win_hist["o3"] = "8h_avg"
        if co_8h is not None:
            naqi_inputs["co"] = co_8h
            avg_win_hist["co"] = "8h_avg"

        # Compute sub-indices directly from hourly modeled PM/NO2/SO2 + 8h rolling O3/CO
        naqi_val, _, _, _, _ = compute_cpcb_naqi(naqi_inputs, enforce_min_pollutants=False)
        all_raw_points.append({"ts": ts, "pm25": pm25, "pm10": pm10, "naqi": naqi_val})

    if days == 1:
        raw_points = all_raw_points[-24:]
    else:
        # Restrict warmup-padded fetch strictly to the requested N-day span anchored at the latest available point
        if all_raw_points:
            last_date = date.fromisoformat(all_raw_points[-1]["ts"][:10])
            cutoff_day = (last_date - timedelta(days=days - 1)).isoformat()
            raw_points = [p for p in all_raw_points if p["ts"][:10] >= cutoff_day]
        else:
            raw_points = []

    points = []
    if days == 1:
        for p in raw_points:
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
                "full_time": f"{day} (Daily Mean, IST)",
                "pm25": round(sum(pms) / len(pms), 1) if pms else None,
                "pm10": round(sum(p10s) / len(p10s), 1) if p10s else None,
                "naqi": round(sum(naqis) / len(naqis)) if naqis else None,
            })

    valid_naqi = [p for p in points if p.get("naqi") is not None]
    min_pt = min(valid_naqi, key=lambda x: x["naqi"]) if valid_naqi else None
    max_pt = max(valid_naqi, key=lambda x: x["naqi"]) if valid_naqi else None

    start_time_ist = points[0]["full_time"] if points else None
    end_time_ist = points[-1]["full_time"] if points else None
    if points:
        start_d = raw_points[0]["ts"][:10]
        end_d = raw_points[-1]["ts"][:10]
        if start_d == end_d:
            date_range_label = f"{start_d} ({raw_points[0]['ts'][11:16]}–{raw_points[-1]['ts'][11:16]} IST)"
        else:
            date_range_label = f"{start_d} to {end_d} (IST)"
    else:
        date_range_label = "No historical observations"

    return {
        "days": days,
        "source": "Open-Meteo CAMS Historical Reanalysis Archive (modeled grid, not physical station logs)",
        "index_methodology": "Hourly modeled PM/NO2/SO2 with 8h rolling CO & O3 (>=6/8h required) before CPCB sub-index breakpoints",
        "timezone": "Asia/Kolkata (IST)",
        "location_name": location_name,
        "latitude": round(latitude, 4) if latitude is not None else None,
        "longitude": round(longitude, 4) if longitude is not None else None,
        "start_time_ist": start_time_ist,
        "end_time_ist": end_time_ist,
        "date_range_label": date_range_label,
        "points": points,
        "min_point": min_pt,
        "max_point": max_pt,
    }


async def fetch_open_meteo_history(
    latitude: float,
    longitude: float,
    days: int = 1,
    location_name: Optional[str] = None,
) -> Dict[str, object]:
    """Fetch 24h / 7d / 30d historical CAMS air quality series with 8h CO/O3 rolling and explicit dates."""
    cache_key = f"aq:hist:v2:{round(latitude, 3)}:{round(longitude, 3)}:{days}"
    cached = await cache_get(cache_key)
    if cached:
        data = json.loads(cached)
        if location_name and not data.get("location_name"):
            data["location_name"] = location_name
        return data

    # Request +1 warmup day so 8-hour rolling O3/CO windows are populated cleanly at hour 0
    fetch_past_days = min(90, days + 1)
    client = get_http_client()
    resp = await client.get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide,ozone",
            "timezone": "Asia/Kolkata",
            "past_days": fetch_past_days,
            "forecast_days": 0,
        },
    )
    resp.raise_for_status()
    hourly = resp.json().get("hourly", {})
    payload = build_open_meteo_history_payload(
        hourly,
        days=days,
        latitude=latitude,
        longitude=longitude,
        location_name=location_name,
    )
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


def compute_monthly_and_annual_trends(
    times: List[str],
    pms: List[Optional[float]],
    *,
    location_name: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> Dict[str, object]:
    """Compute monthly bars (flagging partial months) and matched calendar-day annual PM2.5/NAQI trends."""
    by_ym: Dict[Tuple[int, int], list] = defaultdict(list)
    by_ym_days: Dict[Tuple[int, int], set] = defaultdict(set)
    valid_records: List[Tuple[str, date, float]] = []

    for ts, val in zip(times, pms):
        if val is None or not ts or len(ts) < 10:
            continue
        fval = float(val)
        if not math.isfinite(fval):
            continue
        try:
            d_obj = date.fromisoformat(ts[:10])
        except ValueError:
            continue
        valid_records.append((ts, d_obj, fval))
        by_ym[(d_obj.year, d_obj.month)].append(fval)
        by_ym_days[(d_obj.year, d_obj.month)].add(d_obj)

    if not valid_records:
        return {
            "source": "Open-Meteo CAMS Atmospheric Reanalysis Archive (modeled grid — not physical CPCB sensors)",
            "comparison_window": "Unavailable",
            "location_name": location_name,
            "latitude": round(latitude, 4) if latitude is not None else None,
            "longitude": round(longitude, 4) if longitude is not None else None,
            "coverage_start_date": None,
            "coverage_end_date": None,
            "last_timestamp_ist": None,
            "comparison_metric": "pm25_unrounded_mean",
            "monthly_bars": [],
            "annual_summary": [],
            "most_polluted": None,
            "least_polluted": None,
            "latest_partial_month": None,
            "overall_change_pct": None,
        }

    first_ts, first_date, _ = min(valid_records, key=lambda x: x[0])
    last_ts, last_date, _ = max(valid_records, key=lambda x: x[0])
    last_yr, last_mo, last_day = last_date.year, last_date.month, last_date.day
    is_latest_ytd = (last_mo, last_day) < (12, 31)

    matched_cutoff_label = (
        f"Jan 1–{MONTH_NAMES[last_mo]} {last_day}" if is_latest_ytd else "Jan 1–Dec 31"
    )

    by_year_matched: Dict[int, list] = defaultdict(list)
    by_year_days: Dict[int, set] = defaultdict(set)
    for _ts, d_obj, fval in valid_records:
        if (d_obj.month, d_obj.day) <= (last_mo, last_day):
            by_year_matched[d_obj.year].append(fval)
            by_year_days[d_obj.year].add(d_obj)

    monthly_bars = []
    for (yr, mo), vals in sorted(by_ym.items()):
        avg_pm_unrounded = sum(vals) / len(vals)
        avg_pm = round(avg_pm_unrounded, 1)
        naqi_est = compute_sub_index("pm25", avg_pm_unrounded) or 0
        days_in_month = calendar.monthrange(yr, mo)[1]
        cov_dates = sorted(by_ym_days[(yr, mo)])
        days_covered = len(cov_dates)
        is_partial = days_covered < days_in_month
        cov_start = cov_dates[0].isoformat()
        cov_end = cov_dates[-1].isoformat()
        partial_range = (
            f"{MONTH_NAMES[mo]} {cov_dates[0].day}–{cov_dates[-1].day}, {yr}"
            if cov_dates[0].day != cov_dates[-1].day
            else f"{MONTH_NAMES[mo]} {cov_dates[0].day}, {yr}"
        )
        monthly_bars.append({
            "year": yr,
            "month": mo,
            "label": f"{MONTH_NAMES[mo]} {yr} (Partial: {partial_range})" if is_partial else f"{MONTH_NAMES[mo]} {yr}",
            "short_label": f"{MONTH_NAMES[mo]} '{str(yr)[2:]}*" if is_partial else f"{MONTH_NAMES[mo]} '{str(yr)[2:]}",
            "pm25": avg_pm,
            "naqi": naqi_est,
            "category": naqi_category(naqi_est),
            "color": _band_hex(naqi_est),
            "is_partial": is_partial,
            "days_covered": days_covered,
            "days_in_month": days_in_month,
            "coverage_start": cov_start,
            "coverage_end": cov_end,
        })

    annual_summary = []
    prev_raw_pm = None
    for yr, vals in sorted(by_year_matched.items()):
        raw_pm = sum(vals) / len(vals)
        avg_pm = round(raw_pm, 1)
        naqi_est = compute_sub_index("pm25", raw_pm) or 0
        # Calculate annual PM2.5 percentage change strictly from unrounded matched-window PM2.5 means
        pm25_yoy = round(((raw_pm - prev_raw_pm) / prev_raw_pm) * 100.0, 1) if prev_raw_pm else None
        prev_raw_pm = raw_pm
        is_ytd = yr == last_yr and is_latest_ytd
        yr_days = sorted(by_year_days[yr])
        annual_summary.append({
            "year": yr,
            "label": f"{yr} YTD" if is_ytd else str(yr),
            "period_label": f"{matched_cutoff_label} (YTD)" if is_ytd else f"{matched_cutoff_label} (Matched)",
            "pm25": avg_pm,
            "pm25_unrounded": round(raw_pm, 4),
            "naqi": naqi_est,
            "color": _band_hex(naqi_est),
            "yoy_change_pct": pm25_yoy,
            "yoy_metric": "pm25_unrounded_mean",
            "is_partial": is_ytd,
            "days_covered": len(yr_days),
            "hours_count": len(vals),
            "coverage_start": yr_days[0].isoformat() if yr_days else f"{yr}-01-01",
            "coverage_end": yr_days[-1].isoformat() if yr_days else None,
        })

    complete_months = [m for m in monthly_bars if not m["is_partial"]]
    rank_pool = complete_months or monthly_bars
    most_polluted = max(rank_pool, key=lambda x: x["naqi"]) if rank_pool else None
    least_polluted = min(rank_pool, key=lambda x: x["naqi"]) if rank_pool else None
    latest_partial_month = monthly_bars[-1] if (monthly_bars and monthly_bars[-1]["is_partial"]) else None

    overall_pct = None
    if len(annual_summary) >= 2 and annual_summary[0]["pm25_unrounded"] > 0:
        first_u = annual_summary[0]["pm25_unrounded"]
        last_u = annual_summary[-1]["pm25_unrounded"]
        overall_pct = round(((last_u - first_u) / first_u) * 100.0, 1)

    return {
        "source": "Open-Meteo CAMS Atmospheric Reanalysis Archive (modeled grid — not physical CPCB sensors)",
        "comparison_window": f"{matched_cutoff_label} matched across all years",
        "comparison_metric": "pm25_unrounded_mean",
        "location_name": location_name,
        "latitude": round(latitude, 4) if latitude is not None else None,
        "longitude": round(longitude, 4) if longitude is not None else None,
        "coverage_start_date": first_date.isoformat(),
        "coverage_end_date": last_date.isoformat(),
        "last_timestamp_ist": last_ts.replace("T", " ") + " IST",
        "monthly_bars": monthly_bars,
        "annual_summary": annual_summary,
        "most_polluted": most_polluted,
        "least_polluted": least_polluted,
        "latest_partial_month": latest_partial_month,
        "overall_change_pct": overall_pct,
    }


async def fetch_open_meteo_monthly_trends(
    latitude: float,
    longitude: float,
    location_name: Optional[str] = None,
) -> Dict[str, object]:
    """Compute 2023–2026 monthly & annual CAMS PM2.5/NAQI trends with exact YTD coverage."""
    cache_key = f"aq:monthly:v3:{round(latitude, 3)}:{round(longitude, 3)}"
    cached = await cache_get(cache_key)
    if cached:
        data = json.loads(cached)
        if location_name and not data.get("location_name"):
            data["location_name"] = location_name
        return data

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
    payload = compute_monthly_and_annual_trends(
        hourly.get("time", []),
        hourly.get("pm2_5", []),
        location_name=location_name,
        latitude=latitude,
        longitude=longitude,
    )
    await cache_set(cache_key, json.dumps(payload), ttl_seconds=21600)
    return payload
