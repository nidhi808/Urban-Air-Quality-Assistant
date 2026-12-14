"""WP12 Data-Integrity Regression Suite:
- Annual YTD vs full year detection & matched calendar-day comparisons
- Partial December monthly coverage
- Unrounded PM2.5 YoY & overall percentage math
- CO unit conversion, 4-decimal precision, unverified-unit & missing N/A handling
- CPCB 24h (PM/NO2/SO2) & 8h (CO/O3) averaging windows, insufficient-window exclusion, max eligible sub-index
- Historical O3/CO 8h rolling averages, date range labels & IST timezone consistency
- Selected location coordinate resolution & separation of CAMS vs physical CPCB station data
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import app.main as main_mod
from app.data_providers.aggregator import _fetch_overview
from app.data_providers.open_meteo_client import (
    build_open_meteo_history_payload,
    compute_monthly_and_annual_trends,
)
from app.data_providers.openaq_client import (
    _convert_units,
    _convert_units_with_meta,
    fetch_openaq_nearby_stations,
)
from app.data_providers.validator import IST, validate_pollutants
from app.engines.naqi import compute_cpcb_naqi, compute_cpcb_naqi_detailed
from app.ml.predictor import predict_pm25_horizons
from app.schemas import (
    AirQualityOverview,
    DataSourceTier,
    FreshnessStatus,
    HourlyForecastPoint,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


def _generate_hourly_series(
    start_date: str,
    end_date: str,
    value_fn,
) -> tuple[list[str], list[float]]:
    cur = datetime.fromisoformat(f"{start_date}T00:00:00")
    end_dt = datetime.fromisoformat(f"{end_date}T23:00:00")
    times: list[str] = []
    vals: list[float] = []
    while cur <= end_dt:
        times.append(cur.strftime("%Y-%m-%dT%H:00"))
        vals.append(float(value_fn(cur)))
        cur += timedelta(hours=1)
    return times, vals


# ---------------------------------------------------------------------------
# 1 & 3 & 7. Partial-year YTD, Partial Dec, Matched Calendar Days & Unrounded PM2.5 %
# ---------------------------------------------------------------------------

def test_december_ytd_matched_calendar_windows_and_partial_month():
    # Give Dec 5–31 in 2023–2025 an extreme 500 ug/m3 value: matched Jan 1–Dec 4 comparison must EXCLUDE it!
    def _val_fn(dt: datetime) -> float:
        if dt.month == 12 and dt.day >= 5:
            return 500.0
        base = {2023: 43.73274, 2024: 34.9097, 2025: 35.61768, 2026: 39.15282}[dt.year]
        return base

    times, vals = _generate_hourly_series("2023-01-01", "2026-12-04", _val_fn)
    res = compute_monthly_and_annual_trends(
        times,
        vals,
        location_name="Vasind",
        latitude=19.4063,
        longitude=73.2610,
    )

    assert res["coverage_start_date"] == "2023-01-01"
    assert res["coverage_end_date"] == "2026-12-04"
    assert res["last_timestamp_ist"] == "2026-12-04 23:00 IST"
    assert res["comparison_window"] == "Jan 1–Dec 4 matched across all years"
    assert res["comparison_metric"] == "pm25_unrounded_mean"
    assert res["location_name"] == "Vasind"
    assert res["latitude"] == 19.4063
    assert res["longitude"] == 73.261

    annual = {item["year"]: item for item in res["annual_summary"]}
    assert annual[2023]["label"] == "2023"
    assert annual[2023]["is_partial"] is False
    assert annual[2024]["label"] == "2024"
    assert annual[2025]["label"] == "2025"
    assert annual[2026]["label"] == "2026 YTD"
    assert annual[2026]["is_partial"] is True
    assert annual[2026]["coverage_end"] == "2026-12-04"
    assert annual[2026]["days_covered"] == 338
    assert "YTD" in annual[2026]["period_label"]

    # Dec 5–31 extreme 500.0 values in 2023–2025 MUST be excluded from matched Jan 1–Dec 4 means
    assert round(annual[2023]["pm25_unrounded"], 3) == 43.733
    assert round(annual[2024]["pm25_unrounded"], 3) == 34.910
    assert round(annual[2025]["pm25_unrounded"], 3) == 35.618
    assert round(annual[2026]["pm25_unrounded"], 3) == 39.153

    # Unrounded PM2.5 percentage changes (NOT integer NAQI changes!)
    assert annual[2024]["yoy_change_pct"] == -20.2  # (34.9097 - 43.73274) / 43.73274 * 100 = -20.17 -> -20.2
    assert annual[2025]["yoy_change_pct"] == 2.0    # (35.61768 - 34.9097) / 34.9097 * 100 = +2.03 -> +2.0
    assert annual[2026]["yoy_change_pct"] == 9.9    # (39.15282 - 35.61768) / 35.61768 * 100 = +9.93 -> +9.9
    assert res["overall_change_pct"] == -10.5       # (39.15282 - 43.73274) / 43.73274 * 100 = -10.47 -> -10.5

    # Dec 2026 has only 4/31 days -> marked partial and excluded from completed-month extremes
    dec26 = res["monthly_bars"][-1]
    assert dec26["year"] == 2026 and dec26["month"] == 12
    assert dec26["is_partial"] is True
    assert dec26["days_covered"] == 4
    assert dec26["days_in_month"] == 31
    assert dec26["coverage_start"] == "2026-12-01"
    assert dec26["coverage_end"] == "2026-12-04"
    assert "Partial" in dec26["label"]
    assert res["latest_partial_month"]["year"] == 2026
    assert res["most_polluted"]["is_partial"] is False
    assert res["least_polluted"]["is_partial"] is False


def test_full_december_31_year_not_marked_ytd():
    times, vals = _generate_hourly_series("2025-01-01", "2026-12-31", lambda dt: 40.0)
    res = compute_monthly_and_annual_trends(times, vals, location_name="Mumbai", latitude=19.076, longitude=72.8777)
    annual = {item["year"]: item for item in res["annual_summary"]}
    assert annual[2026]["label"] == "2026"
    assert annual[2026]["is_partial"] is False
    assert res["latest_partial_month"] is None
    assert res["comparison_window"] == "Jan 1–Dec 31 matched across all years"


# ---------------------------------------------------------------------------
# 2. CO Conversion, Precision, Unverified Units, and Missing Data Integrity
# ---------------------------------------------------------------------------

def test_co_precision_unverified_units_and_missing_preservation():
    # Raw OpenAQ CO 1.05 ppb -> 0.00120225 mg/m3 preserved at 4 decimal places (NOT rounded to 0.0!)
    conv, method, warn = _convert_units_with_meta("co", 1.05, "ppb")
    assert method == "ppb -> mg/m3 (* 0.001145)"
    assert conv is not None and abs(conv - 0.00120225) < 1e-9
    assert warn is not None and "without heuristic rescaling" in warn

    cleaned, _ = validate_pollutants({"co": conv, "nh3": None, "no2": float("nan"), "pm25": -5.0})
    assert cleaned.co == 0.0012
    assert cleaned.nh3 is None
    assert cleaned.no2 is None
    assert cleaned.pm25 is None

    # Unknown or empty unit must NOT silently pass raw magnitude through as canonical unit
    bad_conv, bad_method, bad_warn = _convert_units_with_meta("co", 1.05, "")
    assert bad_conv is None
    assert bad_method == "unverified_unit"
    assert bad_warn is not None and "Unverified OpenAQ unit" in bad_warn

    bad_pm, bad_pm_method, _ = _convert_units_with_meta("pm25", 45.0, "unknown_unit")
    assert bad_pm is None
    assert bad_pm_method == "unverified_unit"
    assert _convert_units("co", 1000.0, "ppb") == 1.145


# ---------------------------------------------------------------------------
# 4. CPCB 24h & 8h Averaging Windows & Spot Exclusion
# ---------------------------------------------------------------------------

def test_openaq_cpcb_rolling_windows_and_spot_exclusion():
    now_utc = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    def _hourly_rows(hours_count: int, value: float):
        return [
            {
                "value": value,
                "period": {"datetimeTo": {"utc": (now_utc - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")}},
            }
            for h in range(hours_count)
        ]

    class FakeResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload

        def json(self):
            return self._payload

    # Scenario A: pm25 (20/24h -> 24h_avg), pm10 (20/24h -> 24h_avg), no2 (20/24h -> 24h_avg),
    # o3 (7/8h -> 8h_avg), co (7/8h -> 8h_avg at 1.05 ppb), BUT so2 only has 5/24h (< 16h required) with huge 150 ppb spike!
    class FakeClientA:
        async def get(self, url, headers=None, params=None, timeout=None):
            if url.endswith("/v3/locations"):
                return FakeResp({
                    "results": [{
                        "id": 3409484,
                        "name": "Test Station",
                        "coordinates": {"latitude": 19.23, "longitude": 73.15},
                        "provider": {"name": "CPCB"},
                        "sensors": [
                            {"id": 1, "parameter": {"name": "pm25", "units": "µg/m³"}},
                            {"id": 2, "parameter": {"name": "pm10", "units": "µg/m³"}},
                            {"id": 3, "parameter": {"name": "no2", "units": "µg/m³"}},
                            {"id": 4, "parameter": {"name": "so2", "units": "µg/m³"}},
                            {"id": 5, "parameter": {"name": "co", "units": "ppb"}},
                            {"id": 6, "parameter": {"name": "o3", "units": "µg/m³"}},
                        ],
                    }]
                })
            if url.endswith("/latest"):
                ts = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
                return FakeResp({
                    "results": [
                        {"sensorsId": 1, "value": 30.0, "datetime": {"utc": ts}},
                        {"sensorsId": 2, "value": 85.0, "datetime": {"utc": ts}},
                        {"sensorsId": 3, "value": 45.0, "datetime": {"utc": ts}},
                        {"sensorsId": 4, "value": 250.0, "datetime": {"utc": ts}},  # spot spike!
                        {"sensorsId": 5, "value": 1.05, "datetime": {"utc": ts}},
                        {"sensorsId": 6, "value": 40.0, "datetime": {"utc": ts}},
                    ]
                })
            if "/sensors/1/hours" in url:
                return FakeResp({"results": _hourly_rows(20, 49.77)})
            if "/sensors/2/hours" in url:
                return FakeResp({"results": _hourly_rows(20, 112.91)})
            if "/sensors/3/hours" in url:
                return FakeResp({"results": _hourly_rows(20, 71.53)})
            if "/sensors/4/hours" in url:
                # Only 5 hours available -> insufficient for 24h CPCB rule (min 16h)
                return FakeResp({"results": _hourly_rows(5, 250.0)})
            if "/sensors/5/hours" in url:
                return FakeResp({"results": _hourly_rows(7, 1.05)})
            if "/sensors/6/hours" in url:
                return FakeResp({"results": _hourly_rows(7, 25.1)})
            return FakeResp({"results": []})

    async def _run():
        with patch("app.data_providers.openaq_client.get_http_client", return_value=FakeClientA()):
            return await fetch_openaq_nearby_stations(19.23, 73.15, "dummy-key")

    stations = asyncio.run(_run())
    assert len(stations) == 1
    _st, pol, _ts, _fr, _age, flags = stations[0]

    assert pol.averaging_windows["pm25"] == "24h_avg"
    assert pol.averaging_windows["pm10"] == "24h_avg"
    assert pol.averaging_windows["no2"] == "24h_avg"
    assert pol.averaging_windows["co"] == "8h_avg"
    assert pol.averaging_windows["o3"] == "8h_avg"
    assert pol.averaging_windows["so2"] == "insufficient_window"
    # CO 1.05 ppb -> 0.0012 mg/m3 preserved (never 0.0)
    assert pol.co == 0.0012
    assert pol.pollutant_provenance["co"]["raw_value"] == 1.05
    assert pol.pollutant_provenance["co"]["raw_unit"] == "ppb"

    detail = compute_cpcb_naqi_detailed(
        pol.model_dump(),
        enforce_min_pollutants=True,
        averaging_windows=pol.averaging_windows,
    )
    # SO2 spot spike (250 ug/m3 -> sub-index 185) MUST be excluded; PM10 (112.91 -> 110) must win!
    assert "so2" in detail["excluded_pollutants"]
    assert "so2" not in detail["sub_indices"]
    assert detail["prominent_pollutant"] == "PM10"
    assert detail["naqi"] == 110
    assert detail["basis"] == "official_cpcb"
    assert "Excluded non-compliant readings: SO2" in detail["note"]
    assert any("Insufficient OpenAQ hourly coverage" in f for f in flags)

    # When fewer than 3 compliant pollutants exist (e.g., all gases insufficient window), official NAQI must return Unavailable
    only_two_compliant = {
        "pm25": "24h_avg",
        "pm10": "24h_avg",
        "no2": "insufficient_window",
        "so2": "spot",
        "co": "insufficient_window",
        "o3": "insufficient_window",
    }
    unavail = compute_cpcb_naqi_detailed(
        {"pm25": 50.0, "pm10": 110.0, "no2": 90.0, "so2": 200.0, "co": 0.5, "o3": 150.0},
        enforce_min_pollutants=True,
        averaging_windows=only_two_compliant,
    )
    assert unavail["naqi"] is None
    assert unavail["category"] == "Unavailable"
    assert unavail["basis"] == "unavailable"


# ---------------------------------------------------------------------------
# 5. Historical Chart 8h O3/CO Rolling & Exact Date Metadata
# ---------------------------------------------------------------------------

def test_historical_chart_8h_o3_co_rolling_and_date_labels():
    # Include Dec 3 warmup + Dec 4 target day. At 2026-12-04T16:00, O3 spikes to 193.0 for 1 hour only!
    # Preceding 7 hours have O3 = 31.0 -> 8h rolling mean = (7*31 + 193) / 8 = 51.25 (NAQI ~51), NOT 263!
    times = []
    pm25_vals = []
    pm10_vals = []
    no2_vals = []
    so2_vals = []
    o3_vals = []
    co_vals = []

    start = datetime(2026, 12, 3, 18, 0)
    for idx in range(30):  # Dec 3 18:00 .. Dec 4 23:00
        ts = (start + timedelta(hours=idx)).strftime("%Y-%m-%dT%H:00")
        times.append(ts)
        pm25_vals.append(30.0)
        pm10_vals.append(40.0)
        no2_vals.append(12.0)
        so2_vals.append(6.0)
        o3_vals.append(193.0 if ts == "2026-12-04T16:00" else 31.0)
        co_vals.append(400.0)  # 0.4 mg/m3

    # Also test early hour where < 6h lookback exists -> 193.0 at index 0 must NOT trigger 8h O3 breakpoint!
    o3_vals[0] = 193.0

    payload = build_open_meteo_history_payload(
        {
            "time": times,
            "pm2_5": pm25_vals,
            "pm10": pm10_vals,
            "nitrogen_dioxide": no2_vals,
            "sulphur_dioxide": so2_vals,
            "ozone": o3_vals,
            "carbon_monoxide": co_vals,
        },
        days=1,
        now_str="2026-12-05T23:00",
        latitude=19.4063,
        longitude=73.2610,
        location_name="Vasind",
    )

    assert len(payload["points"]) == 24
    assert payload["timezone"] == "Asia/Kolkata (IST)"
    assert payload["location_name"] == "Vasind"
    assert payload["date_range_label"] == "2026-12-04 (00:00–23:00 IST)"
    assert payload["start_time_ist"] == "2026-12-04 00:00 IST"
    assert payload["end_time_ist"] == "2026-12-04 23:00 IST"
    assert "8h rolling" in payload["index_methodology"]

    pt_1600 = next(pt for pt in payload["points"] if pt["label"] == "16:00")
    assert pt_1600["full_time"] == "2026-12-04 16:00 IST"
    assert pt_1600["naqi"] is not None and pt_1600["naqi"] < 70  # Never single-hour 263 spike!
    assert payload["max_point"]["full_time"].startswith("2026-12-04")
    assert payload["min_point"]["full_time"].startswith("2026-12-04")


# ---------------------------------------------------------------------------
# 6 & 7. Selected City Coordinates Separation & Existing ML Artifact Preservation
# ---------------------------------------------------------------------------

def test_aggregator_preserves_city_coords_separate_from_station_and_ml_cams():
    now_ist = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
    st_meta = StationMetadata(
        station_id="3409484",
        station_name="Sidhi Vinayak Nagar, Ulhasnagar - MPCB",
        provider="CPCB",
        distance_km=21.79,
        latitude=19.235581,
        longitude=73.159121,
    )
    st_pol = PollutantSet(
        pm25=49.77,
        pm10=112.91,
        no2=71.53,
        averaging_windows={"pm25": "24h_avg", "pm10": "24h_avg", "no2": "24h_avg"},
    )
    hourly_pts = [
        HourlyForecastPoint(
            timestamp_ist=(now_ist - timedelta(hours=30 - i)).isoformat(),
            hour_label=(now_ist - timedelta(hours=30 - i)).strftime("%H:%M"),
            pm25=32.0 + (i % 6),
            temperature_c=26.0,
            relative_humidity_pct=60.0,
            wind_speed_kmh=8.0,
            surface_pressure_hpa=1012.0,
            precipitation_mm=0.0,
        )
        for i in range(55)
    ]
    cams_pol = PollutantSet(pm25=34.0, pm10=50.0, no2=20.0)
    wx = WeatherSnapshot(temperature_c=25.0, relative_humidity_pct=60.0, wind_speed_kmh=8.0, surface_pressure_hpa=1012.0)

    async def _mock_om(*_a, **_kw):
        return cams_pol, wx, hourly_pts, []

    async def _mock_oaq(*_a, **_kw):
        return [(st_meta, st_pol, now_ist, FreshnessStatus.LIVE, 10, [])]

    async def _mock_none(*_a, **_kw):
        return []

    async def _run():
        with patch("app.data_providers.aggregator.cache_get", return_value=None), patch(
            "app.data_providers.aggregator.cache_set"
        ), patch("app.data_providers.aggregator.fetch_open_meteo_context", side_effect=_mock_om), patch(
            "app.data_providers.aggregator.fetch_cpcb_ogd_stations", side_effect=_mock_none
        ), patch("app.data_providers.aggregator.fetch_openaq_nearby_stations", side_effect=_mock_oaq), patch(
            "app.data_providers.aggregator.fetch_waqi_station", return_value=None
        ), patch("app.data_providers.aggregator.fetch_waqi_regional_bounds", side_effect=_mock_none), patch(
            "app.data_providers.aggregator.save_station_observations"
        ):
            return await _fetch_overview(
                location_id="vasind",
                city_name="Vasind",
                state="Maharashtra",
                latitude=19.4063,
                longitude=73.2610,
                cache_key="test:vasind",
                force_refresh=True,
            )

    ov = asyncio.run(_run())
    # Selected location coords stay Vasind (19.4063, 73.261), separate from Ulhasnagar physical station (19.235581, 73.159121)
    assert ov.latitude == 19.4063
    assert ov.longitude == 73.261
    assert ov.station.latitude == 19.235581
    assert ov.station.longitude == 73.159121
    assert ov.naqi == 110
    assert ov.naqi_basis == "official_cpcb"
    assert "XGBoost" in ov.ml_forecast.model_name
    # CAMS forecast predicts modeled CAMS trajectory, not physical station PM2.5 blended
    assert "CAMS" in (ov.ml_forecast.data_provenance or "")


def test_community_and_impact_custom_coords_and_3dec_cache_bucket(tmp_path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import app.db.database as db_mod
    from app.data_providers.aggregator import get_air_quality_by_coords
    from app.schemas import ActionLogInput, CommunityReportInput

    # 1. Verify 3-decimal (~110m) coordinate cache key separation instead of 2-decimal (~1.1km)
    captured_keys: list[tuple[str, str]] = []

    async def _fake_fetch_overview(location_id: str, cache_key: str, **_kw):
        captured_keys.append((location_id, cache_key))
        return AirQualityOverview(
            city_id=location_id,
            city_name="Custom",
            state="Maharashtra",
            latitude=19.406,
            longitude=73.261,
            source_tier=DataSourceTier.CAMS_MODEL,
            freshness=FreshnessStatus.FORECAST,
            is_ground_measured=False,
            station=StationMetadata(station_name="CAMS", provider="Open-Meteo"),
            pollutants=PollutantSet(pm25=30.0),
            naqi=50,
            naqi_category="Good",
            naqi_validity_note="Test",
            weather=WeatherSnapshot(),
            ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
        )

    async def _run_coords():
        with patch("app.data_providers.aggregator._fetch_overview", side_effect=_fake_fetch_overview):
            await get_air_quality_by_coords(19.4063, 73.2610, name="Spot A")
            await get_air_quality_by_coords(19.4099, 73.2649, name="Spot B")

    asyncio.run(_run_coords())
    assert len(captured_keys) == 2
    assert captured_keys[0] != captured_keys[1]
    assert captured_keys[0][1].startswith("aq:coords:v4:19.406:73.261:")
    assert captured_keys[1][1].startswith("aq:coords:v4:19.41:73.265:")

    # 2. Verify Community radius filtering & Impact coordinate resolution using isolated SQLite DB
    db_file = tmp_path / "test_wp12_coords.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db_mod.Base.metadata.create_all(bind=engine)

    with patch.object(db_mod, "_ENGINE", engine), patch.object(db_mod, "_SessionLocal", SessionLocal):
        try:
            # Add reports for Mumbai (legacy no coords), Vasind, and Nagpur
            db_mod.add_community_report(
                CommunityReportInput(city_id="mumbai", neighborhood="Dadar TT", observation_type="traffic_idling"),
                author_user_id="u1",
            )
            db_mod.add_community_report(
                CommunityReportInput(
                    city_id="vasind",
                    neighborhood="Vasind Station",
                    observation_type="smoky_evening",
                    lat=19.4063,
                    lon=73.2610,
                    location_name="Vasind",
                ),
                author_user_id="u1",
            )
            db_mod.add_community_report(
                CommunityReportInput(
                    city_id="coords_mumbai",
                    neighborhood="Sitabuldi Square",
                    observation_type="construction_dust",
                    severity="high",
                    lat=21.1458,
                    lon=79.0882,
                    location_name="Nagpur",
                ),
                author_user_id="u1",
            )

            # Querying Nagpur coords MUST isolate Nagpur reports (excluding Mumbai & Vasind > 35km away)
            client = TestClient(main_mod.app)
            r_comm = client.get("/api/community/mumbai?lat=21.1458&lon=79.0882&location_name=Nagpur")
            assert r_comm.status_code == 200
            reps = r_comm.json()["reports"]
            assert len(reps) == 1
            assert reps[0]["neighborhood"] == "Sitabuldi Square"
            assert reps[0]["latitude"] == 21.1458
            assert reps[0]["longitude"] == 79.0882
            assert reps[0]["location_name"] == "Nagpur"

            # Impact endpoint with lat/lon must call _resolve_aq with custom Nagpur coordinates (not Mumbai preset!)
            db_mod.add_action_log(ActionLogInput(profile_id="u_nagpur", action_id="certified_hepa_monitor", duration_minutes=60.0))
            user_nagpur = main_mod.AuthenticatedUser(user_id="u_nagpur")
            main_mod.app.dependency_overrides[main_mod._require_authenticated_user] = lambda: user_nagpur
            seen_resolve_args: list[tuple] = []

            async def _fake_resolve_aq(cid, lat=None, lon=None, location_name=None, **_kw):
                seen_resolve_args.append((cid, lat, lon, location_name))
                return AirQualityOverview(
                    city_id=cid,
                    city_name=location_name or "Nagpur",
                    state="Maharashtra",
                    latitude=lat,
                    longitude=lon,
                    source_tier=DataSourceTier.CAMS_MODEL,
                    freshness=FreshnessStatus.FORECAST,
                    is_ground_measured=False,
                    station=StationMetadata(station_name="CAMS", provider="Open-Meteo"),
                    pollutants=PollutantSet(pm25=85.0),
                    naqi=180,
                    naqi_category="Moderate",
                    naqi_validity_note="Test",
                    weather=WeatherSnapshot(),
                    ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
                )

            try:
                with patch("app.main._resolve_aq", side_effect=_fake_resolve_aq):
                    r_imp = client.get("/api/impact/u_nagpur?city_id=mumbai&lat=21.1458&lon=79.0882&location_name=Nagpur")
                    assert r_imp.status_code == 200
                    assert len(seen_resolve_args) == 1
                    assert seen_resolve_args[0] == ("mumbai", 21.1458, 79.0882, "Nagpur")
            finally:
                main_mod.app.dependency_overrides.pop(main_mod._require_authenticated_user, None)
        finally:
            engine.dispose()


def test_single_container_spa_serving_and_cloud_manifests(tmp_path):
    from pathlib import Path
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    repo_root = Path(__file__).resolve().parents[2]
    root_df = (repo_root / "Dockerfile").read_text(encoding="utf-8")
    render_yaml = (repo_root / "render.yaml").read_text(encoding="utf-8")

    assert "node:22-alpine" in root_df
    assert "python:3.12-slim" in root_df
    assert "SERVE_SPA_STATIC=true" in root_df
    assert "USER appuser" in root_df
    assert "${PORT:-8000}" in root_df
    assert "/api/health" in root_df
    assert "dockerfilePath: ./Dockerfile" in render_yaml
    assert "healthCheckPath: /api/health" in render_yaml

    # Verify _mount_spa_routes serves index.html, static assets, keeps /api/* 404, and blocks traversal
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>VayuMitra SPA</body></html>", encoding="utf-8")
    (assets / "app.js").write_text("console.log('ok');", encoding="utf-8")
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_text("top-secret", encoding="utf-8")

    spa_app = FastAPI()

    @spa_app.get("/api/health")
    def _health():
        return {"status": "ok"}

    assert main_mod._mount_spa_routes(spa_app, dist_dir=dist) is True
    c = TestClient(spa_app)

    assert c.get("/api/health").json() == {"status": "ok"}
    assert c.get("/api/nonexistent").status_code == 404
    assert "VayuMitra SPA" in c.get("/").text
    assert "VayuMitra SPA" in c.get("/routine").text
    assert "VayuMitra SPA" in c.get("/some-unknown-route").text
    assert "console.log('ok')" in c.get("/assets/app.js").text
    # Traversal attempt outside dist falls back cleanly or never reads outside_secret
    trav = c.get("/../secret.txt")
    assert "top-secret" not in trav.text


def test_distant_waqi_and_cpcb_stations_rejected_over_50km_and_cams_fallback_used():
    from app.data_providers import aggregator
    from app.data_providers.cpcb_ogd_client import fetch_cpcb_ogd_stations
    from app.data_providers.waqi_client import fetch_waqi_station

    now_iso = datetime.now(IST).isoformat()
    now_cpcb = datetime.now(IST).strftime("%d-%m-%Y %H:%M:%S")

    # 1. WAQI geo feed returns Delhi (28.57, 76.93) when queried for Bengaluru (12.9716, 77.5946)
    waqi_delhi_payload = {
        "status": "ok",
        "data": {
            "idx": 1001,
            "aqi": 200,
            "time": {"iso": now_iso},
            "city": {"name": "Najafgarh, Delhi, India", "geo": [28.5727, 76.9334]},
            "iaqi": {"pm25": {"v": 175}},
        },
    }
    cpcb_delhi_payload = {
        "records": [
            {
                "station": "Najafgarh, Delhi - DPCC",
                "latitude": "28.5727",
                "longitude": "76.9334",
                "last_update": now_cpcb,
                "pollutant_id": "PM2.5",
                "pollutant_avg": "110",
            }
        ]
    }

    class _FakeResp:
        def __init__(self, body):
            self._body = body
            self.status_code = 200

        def json(self):
            return self._body

    class _FakeClient:
        async def get(self, url, **_kwargs):
            if "waqi" in url:
                return _FakeResp(waqi_delhi_payload)
            return _FakeResp(cpcb_delhi_payload)

    async def _check_clients():
        with patch("app.data_providers.waqi_client.get_http_client", return_value=_FakeClient()), patch(
            "app.data_providers.cpcb_ogd_client.get_http_client", return_value=_FakeClient()
        ):
            w_res = await fetch_waqi_station(12.9716, 77.5946, "dummy")
            c_res = await fetch_cpcb_ogd_stations("Vasind", 19.4063, 73.2610, "dummy")
            return w_res, c_res

    w_res, c_res = asyncio.run(_check_clients())
    assert w_res is None
    assert c_res == []

    # 2. Aggregator must reject > 50 km stations and fall back to local CAMS grid
    far_station = (
        StationMetadata(
            station_id="far1",
            station_name="Far Delhi Station",
            provider="WAQI / AQICN",
            distance_km=1727.0,
            latitude=28.5727,
            longitude=76.9334,
        ),
        PollutantSet(pm25=120.0),
        datetime.now(IST),
        FreshnessStatus.LIVE,
        5,
        [],
    )
    cams_poll = PollutantSet(
        pm25=18.5,
        pm10=32.0,
        averaging_windows={"pm25": "hourly_model", "pm10": "hourly_model"},
    )
    wx = WeatherSnapshot(temperature_c=22.0, relative_humidity_pct=70.0, wind_speed_kmh=8.0, timestamp_ist="2026-12-15 00:00 IST")

    async def _fake_om(*_a, **_kw):
        return cams_poll, wx, [], []

    async def _fake_empty(*_a, **_kw):
        return []

    async def _fake_far_waqi(*_a, **_kw):
        return far_station

    async def _cache_miss(*_a, **_kw):
        return None

    async def _cache_noop(*_a, **_kw):
        return None

    async def _run_agg():
        with patch.object(aggregator, "CIRCUITS", aggregator.CIRCUITS), patch.object(
            aggregator, "cache_get", side_effect=_cache_miss
        ), patch.object(aggregator, "cache_set", side_effect=_cache_noop), patch.object(
            aggregator, "fetch_open_meteo_context", side_effect=_fake_om
        ), patch.object(
            aggregator, "fetch_cpcb_ogd_stations", side_effect=_fake_empty
        ), patch.object(
            aggregator, "fetch_openaq_nearby_stations", side_effect=_fake_empty
        ), patch.object(
            aggregator, "fetch_waqi_station", side_effect=_fake_far_waqi
        ), patch.object(
            aggregator, "fetch_waqi_regional_bounds", side_effect=_fake_empty
        ):
            return await aggregator.get_air_quality_by_coords(12.9716, 77.5946, name="Bengaluru", force_refresh=True)

    ov = asyncio.run(_run_agg())
    assert ov.source_tier == DataSourceTier.CAMS_MODEL
    assert ov.station.provider == "Open-Meteo CAMS Model"
    assert ov.latitude == 12.9716 and ov.longitude == 77.5946
    assert ov.pollutants.pm25 == 18.5
    assert all(s.station_name != "Far Delhi Station" for s in ov.nearby_stations)
    assert any("Excluded out-of-area station" in fl for fl in ov.validation_flags)


def test_geocode_uses_open_meteo_fallback_and_real_cache():
    import app.location_hierarchy as lh_mod
    from fastapi.testclient import TestClient

    om_calls = 0

    class _FakeGeoResp:
        def __init__(self, status_code, body=None):
            self.status_code = status_code
            self._body = body or {}

        def json(self):
            return self._body

    class _FakeGeoClient:
        async def get(self, url, **_kwargs):
            nonlocal om_calls
            if "open-meteo" in url:
                om_calls += 1
                return _FakeGeoResp(
                    200,
                    {"results": [{"name": "Nagpur", "admin2": "Nagpur", "admin1": "Maharashtra", "country": "India", "latitude": 21.1463, "longitude": 79.0849}]},
                )
            # Simulate Nominatim timeout on cloud VM
            raise TimeoutError("nominatim blocked")

    client = TestClient(main_mod.app)
    with patch.object(lh_mod, "get_http_client", return_value=_FakeGeoClient()):
        r1 = client.get("/api/geocode", params={"q": "NagpurTestCity"})
        r2 = client.get("/api/geocode", params={"q": "  nagpurtestcity  "})
        hier_coords = asyncio.run(lh_mod.geocode_hierarchical_location("Mumbai GPO", district="Mumbai", state="Maharashtra", pincode="400001"))

    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()[0]["lat"] == 21.1463
    assert r2.json()[0]["lon"] == 79.0849
    assert om_calls == 2  # Once for /api/geocode (second query hit real cache!), once for hier_coords fallback
    assert hier_coords == (21.1463, 79.0849)


def test_indicative_naqi_fallback_and_cams_baseline_anchor():
    from app.data_providers import aggregator

    now_ist = datetime.now(IST)
    spot_station = (
        StationMetadata(
            station_id="st_chakala",
            station_name="Chakala-Andheri East, Mumbai - IITM",
            provider="CPCB",
            distance_km=0.98,
            latitude=19.1107,
            longitude=72.8608,
        ),
        PollutantSet(
            pm25=73.8,
            pm10=89.7,
            o3=46.52,
            co=0.926,
            averaging_windows={"pm25": "insufficient_window", "pm10": "insufficient_window", "o3": "8h_avg", "co": "8h_avg"},
        ),
        now_ist,
        FreshnessStatus.DELAYED,
        90,
        [],
    )
    cams_poll = PollutantSet(pm25=33.1, pm10=50.0, averaging_windows={"pm25": "24h_avg", "pm10": "24h_avg"})
    wx = WeatherSnapshot(temperature_c=22.3, relative_humidity_pct=60.0, wind_speed_kmh=8.0, timestamp_ist=now_ist.strftime("%Y-%m-%dT%H:00"))
    # Include 24h CAMS hourly points so predictor runs real inference / fallback with cams_current_pm25
    from app.schemas import HourlyForecastPoint

    hourly = [
        HourlyForecastPoint(
            timestamp_ist=(now_ist - timedelta(hours=23 - i)).strftime("%Y-%m-%dT%H:00"),
            hour_label=(now_ist - timedelta(hours=23 - i)).strftime("%H:00"),
            pm25=33.1 if i == 23 else 34.0,
            temperature_c=22.3,
            relative_humidity_pct=60.0,
            wind_speed_kmh=8.0,
            surface_pressure_hpa=1010.0,
            precipitation_mm=0.0,
        )
        for i in range(48)
    ]

    async def _ok_om(*_a, **_kw):
        return cams_poll, wx, hourly, []

    async def _empty(*_a, **_kw):
        return []

    async def _one_oaq(*_a, **_kw):
        return [spot_station]

    async def _none_waqi(*_a, **_kw):
        return None

    async def _cache_miss(*_a, **_kw):
        return None

    async def _cache_noop(*_a, **_kw):
        return None

    async def _run():
        with patch.object(aggregator, "cache_get", side_effect=_cache_miss), patch.object(
            aggregator, "cache_set", side_effect=_cache_noop
        ), patch.object(aggregator, "fetch_open_meteo_context", side_effect=_ok_om), patch.object(
            aggregator, "fetch_cpcb_ogd_stations", side_effect=_empty
        ), patch.object(
            aggregator, "fetch_openaq_nearby_stations", side_effect=_one_oaq
        ), patch.object(
            aggregator, "fetch_waqi_station", side_effect=_none_waqi
        ), patch.object(
            aggregator, "fetch_waqi_regional_bounds", side_effect=_empty
        ):
            return await aggregator.get_air_quality_by_coords(19.1136, 72.8697, name="Chakala", force_refresh=True)

    ov = asyncio.run(_run())
    assert ov.naqi is None
    assert ov.naqi_basis == "unavailable"
    assert ov.indicative_naqi is not None and ov.indicative_naqi > 100
    assert ov.indicative_category == "Moderate"
    assert ov.indicative_prominent == "PM25"
    assert ov.ml_forecast.cams_current_pm25 == 33.1


def test_routine_planner_prefers_upcoming_hours_over_past_hours():
    from app.engines.routine_planner import _hourly_pm25_lookup
    from app.schemas import HourlyForecastPoint

    now_ist = datetime.now(IST)
    target_hr = (now_ist + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    past_hr = target_hr - timedelta(hours=24)
    hr_label = target_hr.strftime("%H:00")

    ov = AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.CAMS_MODEL,
        freshness=FreshnessStatus.FORECAST,
        is_ground_measured=False,
        station=StationMetadata(station_name="CAMS", provider="Open-Meteo"),
        naqi=60,
        naqi_category="Satisfactory",
        naqi_validity_note="Test",
        pollutants=PollutantSet(pm25=30.0),
        weather=WeatherSnapshot(),
        hourly_forecast=[
            HourlyForecastPoint(timestamp_ist=past_hr.strftime("%Y-%m-%dT%H:00"), hour_label=hr_label, pm25=95.0),
            HourlyForecastPoint(timestamp_ist=target_hr.strftime("%Y-%m-%dT%H:00"), hour_label=hr_label, pm25=28.5),
        ],
        ml_forecast={"model_name": "anchored_cams_meteorology_baseline"},
    )
    lookup = _hourly_pm25_lookup(ov)
    assert lookup[target_hr.hour] == 28.5


def test_rag_retriever_recall_at_3_and_mrr_benchmark():
    from app.rag.retriever import get_retriever

    retriever = get_retriever()
    benchmark = [
        ("CPCB National Air Quality Index breakpoints 24h average", "cpcb_naqi_methodology"),
        ("N95 FFP2 mask vigorous exercise WHO guidance", "who_personal_actions_euro_2024"),
        ("indoor cooking biomass LPG kitchen exhaust India", "thakur_patel_indoor_india_2023"),
        ("Corsi-Rosenthal DIY box fan HEPA purifier CADR", "diy_filtration_hepa_guidance"),
        ("multimodal commute corridor PM2.5 routing", "multimodal_routing_2022"),
        ("emission factors kg CO2e per passenger km metro petrol car", "ipcc_cea_arai_emissions"),
    ]
    hits_at_3 = 0
    rr_sum = 0.0
    for q, expected_id in benchmark:
        res = retriever.retrieve(q, top_k=3)
        ids = [d["document_id"] for d in res["docs"]]
        if expected_id in ids:
            hits_at_3 += 1
            rr_sum += 1.0 / (ids.index(expected_id) + 1)

    recall_at_3 = hits_at_3 / len(benchmark)
    mrr = rr_sum / len(benchmark)
    assert recall_at_3 >= 0.83
    assert mrr >= 0.70


def test_ml_metrics_endpoint_exposes_classification_evaluation():
    from fastapi.testclient import TestClient

    client = TestClient(main_mod.app)
    r = client.get("/api/ml/metrics")
    assert r.status_code == 200
    body = r.json()
    cls_horizons = (body.get("classification_evaluation") or {}).get("horizons") or {}
    for h in ("1h", "6h", "24h"):
        assert h in cls_horizons
        for metric_k in ("accuracy_pct", "macro_precision", "macro_recall", "macro_f1", "weighted_f1", "severe_f1"):
            assert metric_k in cls_horizons[h]
