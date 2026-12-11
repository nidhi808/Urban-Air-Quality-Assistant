# VayuMitra (`Urban Air Quality Assistant`) — APIs, Data Flow, Fallbacks, Location Coverage, Accuracy & Frontend Screen Architecture

**Last Updated:** `2026-12-06`  
**Audience:** Engineering reviewers, research evaluators, and deployment maintainers. Every endpoint, cache TTL, fallback rule, metric, route, and React component below reflects the current verified codebase.

---

## 1. External APIs Catalog: What Is Fetched, Raw Format, Conversion & Usage

| External API / Feed | Backend File | Endpoints / Queries Called | Raw Format & Units Returned | Normalized Internal Format | When Fetched & Interval Between Fetches | Where Used in App |
|---|---|---|---|---|---|---|
| **OpenAQ v3** | [`openaq_client.py`](backend/app/data_providers/openaq_client.py) | `GET /v3/locations` (`25 km` radius, `limit=60`)<br>`GET /v3/locations/{id}/latest` (top 8 stations)<br>`GET /v3/sensors/{sid}/hours` (top 3 stations) | **JSON**: sensor IDs, UTC/local ISO timestamps, `pm25`, `pm10`, `o3` (`µg/m³` or `mg/m³`), `no2`, `so2`, `nh3`, `co` (`ppb`, `ppm`, `mg/m³`, or `µg/m³`) | UTC → **IST (`+05:30`)**. Rejects sensors older than `6h`. Converts units strictly from provider metadata (`ppb`/`ppm` → `µg/m³`, CO → `mg/m³` at **4 decimals**). Unknown units → `None` (`unverified_unit`). Computes **24h rolling mean** (`≥16/24h` for PM/NO₂/SO₂/NH₃) & **8h rolling mean** (`≥6/8h` for CO/O₃) | On server boot (`warm_city_caches`) + on-demand user request. Cached **10 min (`600s`)** per city/coords unless **Refresh** (`?refresh=true`) is clicked | **Tier 1 Ground Station**: Hero `CPCB NAQI`, WHO ratio, 6 Pollutant Cards (value + averaging window + raw unit trace), Nearby Stations, SQLite `historical_observations` |
| **CPCB / OGD India** | [`cpcb_ogd_client.py`](backend/app/data_providers/cpcb_ogd_client.py) | `GET api.data.gov.in/resource/3b01bcb8...` (`limit=200` city-filtered, then `limit=400` unfiltered within `35 km`) | **JSON**: `records[]` (`station`, `latitude`, `longitude`, `last_update`, `pollutant_id`, `pollutant_avg`) | Parsed as **IST** (`<= 6h` kept). `PM2.5, PM10, NO2, SO2, O3, NH3` in `µg/m³`, `CO` in `mg/m³`. `"NA"` / `""` stays `None` | Pooled concurrently with OpenAQ & WAQI on boot or user request; cached **10 min (`600s`)** | **Tier 1 Ground Station pool** & Nearby Stations table |
| **WAQI / AQICN** | [`waqi_client.py`](backend/app/data_providers/waqi_client.py) | 1. `GET api.waqi.info/feed/geo:{lat};{lon}/`<br>2. `GET api.waqi.info/map/bounds/` (`±0.80°` box ≈ `160 km` regional corridor) | **JSON**: `aqi` and `iaqi.{pm25,pm10,no2,so2,o3,co}.v` (US-EPA sub-indices, **not** physical units) | `pm25` & `pm10` **inverted** via `EPA_PM25_BREAKPOINTS` / `EPA_PM10_BREAKPOINTS` to `µg/m³`. Unverified gas `iaqi` (`no2, so2, o3, co`) **excluded (`None`)**. Tagged `epa_aqi_inversion` | Pooled concurrently on boot/user request; cached **10 min (`600s`)** | **Tier 1 Fallback Station** (if closer/fresher when CPCB/OpenAQ absent) + **Regional Live Map** (`<= 25` stations) |
| **Open-Meteo CAMS & Weather (Forecast)** | [`open_meteo_client.py`](backend/app/data_providers/open_meteo_client.py) | 1. `air-quality-api.open-meteo.com/v1/air-quality` (`past_days=2`, `forecast_days=2`)<br>2. `api.open-meteo.com/v1/forecast` (`past_days=2`, `forecast_days=2`) | **JSON**: parallel hourly arrays in `Asia/Kolkata` (`pm2_5`, `pm10`, `no2`, `so2`, `o3`, `co` in `µg/m³`, `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `surface_pressure`, `precipitation`, `cloud_cover`) | CO `/ 1000` → `mg/m³`. Builds `48h` hourly curve (`-24h` to `+24h`). Computes 24h/8h rolling averages for hourly CAMS NAQI & Tier 2 fallback, plus `inversion_risk`. **Never blended** with ground PM₂.₅ | Same overview bundle: boot warm + on-demand, cached **10 min (`600s`)** | **Weather Glass Card**, **48h PM₂.₅ Curve**, **28 XGBoost features** (`+1h/+6h/+24h`), **Tier 2 CAMS Fallback**, Routine outdoor curve & Indoor ODE input |
| **Open-Meteo Historical Series** | [`open_meteo_client.py`](backend/app/data_providers/open_meteo_client.py) | `air-quality-api.open-meteo.com/v1/air-quality` (`past_days=days+1`, `forecast_days=0`, `days ∈ {1, 7, 30}`) | **JSON**: hourly modeled CAMS grid (`Asia/Kolkata`, ends `yesterday 23:00 IST`) | Applies trailing **8h rolling mean** (`≥6/8h`) to CO & O₃ before CPCB breakpoints. Groups into `24h` (`1h`), `7d` (`3h`), or `30d` (`daily`) + Min/Max & `date_range_label` | When Dashboard loads, user changes `24h / 7d / 30d`, `Compare City`, or selected location. Cached **30 min (`1800s`)** | **Historical Air Quality Data Chart** (Line/Bar + Min/Max cards) |
| **Open-Meteo Multi-Year Archive** | [`open_meteo_client.py`](backend/app/data_providers/open_meteo_client.py) | `air-quality-api.open-meteo.com/v1/air-quality` (`start_date=2023-01-01`, `end_date=yesterday`) | **JSON**: hourly `pm2_5` array (`2023-01-01T00:00` → `yesterday 23:00 IST`) | Detects actual last available date → marks incomplete year **`2026 YTD`**, partial month **`Dec 2026 (Partial)`**, matched calendar-day annual windows, and unrounded PM₂.₅ YoY `%` | When Dashboard loads or selected location changes. Cached **6 hours (`21600s`)** | **2023–2026 Monthly & Annual Trends** Bar Chart, Annual YoY card, Partial Month notice |
| **OSM Nominatim** | [`main.py`](backend/app/main.py), [`location_hierarchy.py`](backend/app/location_hierarchy.py) | `GET nominatim.openstreetmap.org/search` & `/reverse` (`format=jsonv2`) | **JSON**: `lat`, `lon`, `display_name`, `address` (`suburb`, `county`, `state_district`, `state`, `postcode`) | Resolved `(lat, lon)` + hierarchical labels | On Area Search (`350ms` debounce), Region Picker resolution, or Live GPS detection. Hierarchical results cached **24 hours (`86400s`)** | Top navbar Search, Breadcrumbs, **Region / Pincode Picker** |
| **India Post Pincode** | [`location_hierarchy.py`](backend/app/location_hierarchy.py) | `GET api.postalpincode.in/pincode/{pin}` | **JSON**: `PostOffice[]` (`Name`, `Block`, `District`, `State`, `Country`) | Mapped to Country → State → District → Taluka → Area list + Nominatim `(lat, lon)` | Only when user enters a 6-digit Indian pincode in **Region / Pincode**. Cached **24 hours (`86400s`)** | **LocationPicker** modal |
| **Google Gemini API** *(Optional)* | [`assistant.py`](backend/app/rag/assistant.py) | `google-genai` `models.generate_content` (`gemini-2.5-flash`, `12s` timeout) | **Prompt text** (live `aq`, household plan, top-3 TF-IDF chunks) | Grounded answer + verified `CitationItem[]` + `confidence_level` | Only when user sends a chat question. Cached **90s** (`CHAT_CACHE_TTL_SECONDS=90`) isolated by `user_id` + location + IoT state | **AI Assistant** tab (`ChatScreen.jsx`) |
| **Google Identity Services** *(Optional)* | [`auth.py`](backend/app/auth.py) | `id_token.verify_oauth2_token(...)` | Signed Google ID Token JWT (`sub`, `email`, `name`) | Links/creates `UserRow` (`google_sub`) + issues `HttpOnly` session cookie & `csrf_token` | Only when user clicks **Sign in with Google** (when `GOOGLE_CLIENT_ID` is configured) | **AuthPanel** Sign-In |
| **IoT Sensor Ingestion** *(Optional, disabled by default)* | [`main.py`](backend/app/main.py) | `POST /api/iot/indoor` (`ENABLE_IOT_INGESTION=true` + Bearer/`X-Device-Token`) | **JSON**: `{profile_id, pm25, co2_ppm, temperature_c, humidity_pct}` | Validated finite non-negative bounds (`pm25: 0..2000`), saved in SQLite `iot_indoor_readings` | Whenever an authenticated device/ESP32 POSTs | **Indoor Advisor** `measured_indoor_pm25_ug_m3` + Action Plan / Chat context |

---

## 2. When Data Is Fetched, Fetch Intervals & Production Deployment Flow

> **Important Architectural Fact:** VayuMitra has **no periodic background cron job or browser `setInterval` polling loop**. External API calls only happen at **(1) server startup cache warm** and **(2) on-demand when users open pages, change locations, or click Refresh**.

```mermaid
flowchart TD
    Startup["Container Startup: FastAPI lifespan()"] -->|"Once at boot"| Warm["warm_city_caches() for 7 preset cities"]
    UserReq["User Opens / Switches Location / Clicks Refresh"] --> Nginx["Nginx Reverse Proxy (:80)\nlimit_req 20r/s burst=30\n/api/* -> backend:8000"]
    Nginx --> RL["FastAPI Rate-Limit Middleware\n120/min API | 15/min Chat | 10/min Refresh"]
    RL --> L1{"L1 In-Memory TTLCache\n(60s TTL, max 256)"}
    L1 -->|"Hit (<0.1ms)"| Resp["Return Cached JSON Response"]
    L1 -->|"Miss"| Bypass{"refresh=true?"}
    Bypass -->|"No"| L2{"L2 Redis (if REDIS_URL)\nor L2 Fallback TTLCache\n(Overview 600s | Hist 1800s | Trends 21600s | Geo 86400s)"}
    L2 -->|"Hit"| Resp
    L2 -->|"Miss"| CB
    Bypass -->|"Yes"| CB{"Per-Provider Circuit Breaker\n(3 failures or HTTP 429 -> 120s cooldown)"}
    CB -->|"closed_healthy"| Fetch["Parallel Async HTTPX Fetch (asyncio.gather)\nOpen-Meteo | CPCB OGD | OpenAQ | WAQI"]
    CB -->|"open_cooldown"| Skip["Skip failing provider cleanly\nCascade to next tier / fallback"]
    Fetch --> Norm["Validate Units, Apply 24h/8h Windows,\nRun XGBoost ML (CAMS-only), Log to SQLite WAL"]
    Skip --> Norm
    Norm --> WriteCache["Write L1 + L2 Cache & Return JSON"]
```

### What Happens During Deployment (`docker compose up`)
1. **`backend` container starts (`uvicorn app.main:app --workers 1`):**
   - Validates production env invariants (`_validate_production_configuration`), initializes SQLite (`data/urban_aq.db` in WAL mode), loads `ml_artifacts/pm25_forecaster.joblib` + `forecaster_metrics.json`, builds the TF-IDF retriever, and starts `warm_city_caches()` in the background for the 7 default cities.
2. **Nginx (`web` container on `:80`) serves the static Vite SPA** and proxies `/api/*` directly to `backend:8000` with rate limiting (`20 req/s`, `burst=30`), so CORS stays clean on single-origin `http://localhost` (or your deployed domain).
3. **Cache persistence across users:** Any location fetched once by User A (for overview `10m`, history `30m`, trends `6h`, geocoding `24h`) is served instantly from L1/L2 cache to User B without hitting external upstream rate limits (`429`).
4. **If Redis (`REDIS_URL`) is not running or temporarily disconnects:** `cache.py` automatically falls back to `l1_memory_ttl` (`_LOCAL_EXPIRY`) and waits `30s` (`REDIS_RETRY_COOLDOWN_SECONDS`) before retrying Redis cleanly.

---

## 3. Data Routing Pipeline & Unavailable-Data Fallbacks

### 3.1 Where Each Fetched Value Goes & How It Is Processed

```mermaid
flowchart LR
    subgraph Providers["External Providers"]
        OAQ["OpenAQ v3\n(25 km, <6h sensors)"]
        OGD["CPCB / OGD India\n(35 km, <6h stations)"]
        WAQI["WAQI / AQICN\n(station + 160 km map)"]
        OMC["Open-Meteo CAMS + ERA5\n(forecast + 48h context)"]
        OMH["Open-Meteo Archive\n(24h/7d/30d & 2023-2026)"]
    end

    subgraph Core["Backend Processing (FastAPI)"]
        VAL["validator.py\nBounds + IST + 4-dec CO\n(No 0-imputation)"]
        AGG["aggregator.py\n3-Tier Station Pool\nSort: LIVE -> Nearest km"]
        NAQI["naqi.py\n24h PM/NO2/SO2/NH3\n8h CO/O3 -> max() sub-index"]
        ML["ml/predictor.py\n28 CAMS/ERA5 features ->\nXGBoost +1h/+6h/+24h"]
        DB["SQLite WAL\nhistorical_observations\nprofiles, logs, iot, users"]
        ENG["Deterministic Engines\nRoutine, Exposure, ODE Indoor,\nRoutes, Impact, RAG"]
    end

    OAQ & OGD & WAQI --> VAL --> AGG
    AGG -->|"Tier 1 pollutants"| NAQI
    AGG -->|"Tier 1/2 station summaries"| DB
    OMC -->|"CAMS weather & 48h curve\n(strictly unblended)"| ML
    OMC -->|"Fallback only if Tier 1 empty"| AGG
    AGG & ML -->|"AirQualityOverview"| ENG
    OMH -->|"History (8h CO/O3 rolling) &\nTrends (YTD + unrounded PM2.5 %)"| HIST["/history & /monthly-trends JSON"]
```

### 3.2 Complete Unavailable / Failure Fallback Matrix

| Missing / Failing Component | Exact Trigger Condition | Backend Behavior | User-Visible Output & Safeguard |
|---|---|---|---|
| **OpenAQ / CPCB OGD / WAQI unavailable** | All ground providers timeout, trip circuit breaker (`120s`), or have only stale sensors (`> 6h`) | **Cascades to Tier 2 (`CAMS_MODEL`)**: `Open-Meteo CAMS` trailing 24h/8h values supply pollutants | Badge switches to **`Model Estimate (CAMS)`** (`naqi_basis="cams_model_estimate"`), alert explains no fresh ground station nearby |
| **All AQ & Weather providers unreachable** | Both Tier 1 ground feeds and Open-Meteo fail | **Cascades to Tier 3 (`UNAVAILABLE`)**: empty `PollutantSet` (`None`) | Hero shows **`N/A`** / **`Unavailable`**, `Alerts` advises precautionary air hygiene; **zero numbers are fabricated** |
| **Individual pollutant missing or out-of-range** | Sensor value is `None`, `NaN`, `Inf`, negative, or outside physical bounds | Dropped to **`None`** in `validate_pollutants` with validation flag | Pollutant Card renders **`N/A`** (never `0` or guessed value) |
| **OpenAQ CO / gas has unknown unit** | Sensor `parameter.units` missing or unrecognized (not `ppb`, `ppm`, `mg/m³`, `µg/m³`) | `_convert_units_with_meta` returns `(None, "unverified_unit", warning)` | Card displays **`N/A`** with badge **`Unverified unit (marked unavailable)`**; excluded from NAQI |
| **OpenAQ CO is `1.05` tagged `ppb`** | Provider metadata explicitly says `"ppb"` (`< 10 ppb`) | Converted faithfully (`1.05 * 0.001145 = 0.0012 mg/m³`) with 4-decimal precision + informational flag | Card shows **`0.0012 mg/m³`** (not `0`), `8h Rolling Avg`, and **`Raw feed: 1.05 ppb`** |
| **Spot-only sensor (`<16/24h` or `<6/8h`)** | `/hours` returns insufficient readings or unreachable | `averaging_windows[k]` marked `"insufficient_window"` or `"spot"` | **Excluded from `compute_cpcb_naqi_detailed`**; if `<3` compliant pollutants remain, hero CPCB NAQI shows **`N/A (Unavailable)`** rather than mixing spot gases |
| **ML XGBoost artifact / `<13h` CAMS history missing** | `pm25_forecaster.joblib` missing/corrupt or `<13` valid past CAMS hours | `_fallback_forecast` runs `anchored_cams_meteorology_baseline` (strictly unblended when ground station active) | Forecast card badge turns amber **`CAMS Fallback (Not Trained ML)`**; missing target hours render **`Unavailable`** |
| **External Redis down / absent** | `REDIS_URL` empty or connection fails | Uses L2 in-memory `_LOCAL_EXPIRY`; waits `30s` before retrying Redis | `/api/health` reports `l1_memory_ttl`; app continues working normally |
| **Gemini API down / key missing** | `GEMINI_API_KEY` empty, `>12s` timeout, or SDK error | `_deterministic_grounded_reply` formats retrieved TF-IDF chunks + live numbers | Chat returns grounded summary + citations with badge `Deterministic Grounded Fallback` |
| **Routing Provider not configured** | `ROUTING_PROVIDER` empty or external OSRM/ORS fails | `route_scorer.py` refuses to fabricate distances/exposure | `RoutineScreen` displays explicit **`--`** / configuration notice |
| **No IoT Indoor Sensor paired** | `ENABLE_IOT_INGESTION=false` or `0` rows in `iot_indoor_readings` | `measured_indoor_pm25_ug_m3 = None`; ODE mass-balance runs `1h` scenario estimate | UI clearly labels ODE result as **modeled scenario estimate (`±30%`)**, never real indoor telemetry |
| **User not signed in (`AuthPanel`)** | No valid `vayumitra_session` cookie | Can inspect public Air Quality, preview Routine/Indoor, and chat anonymously; profile edits stay in browser memory | Logging Sustainable Actions, viewing Impact History, saving Profiles, or submitting Community reports prompts Sign-In (`401` server-enforced) |

---

## 4. Which Locations Can Be Fetched & Their Accuracy Levels

### 4.1 Geographic Coverage

| Selection Mechanism | Supported Locations | How Coordinates & Stations Resolve |
|---|---|---|
| **1. Default City Selector** | **7 Pre-configured Cities:** `Mumbai`, `Delhi`, `Pune`, `Bengaluru`, `Nashik`, `Thane`, `Vasind` ([`config.py`](backend/app/config.py)) | Exact city coordinates warmed at startup via `/api/air-quality/{city_id}`. Historical/Trends always query the **selected city's coordinates**, never the distant physical station's coordinates |
| **2. Region / Pincode Tree** | **Curated India Tree** (Mumbai wards, Thane corridor incl. Vasind/Asangaon/Shahapur/Kalyan/Ulhasnagar/Navi Mumbai, Pune, Nashik, New/East/SW Delhi, Bengaluru) + **Any 6-digit Indian Pincode nationwide** ([`location_hierarchy.py`](backend/app/location_hierarchy.py)) | Pincode hits India Post (`api.postalpincode.in`) → OSM Nominatim → `/api/air-quality/coords` |
| **3. Area Search & Live GPS** | **Any town, village, or locality in India** via Search (`/api/geocode`), plus **global browser GPS coordinates** | OSM Nominatim geocodes query (or browser `navigator.geolocation`) → `/api/air-quality/coords` |
| **4. Map Station Click** | Any live station pin on the **Regional Map** (`~160 km` radius corridor) | Clicking a pin switches `liveCoords` explicitly to that monitoring station's coordinates |

### 4.2 Expected Accuracy & Limitations When Deployed

| System Output | True Accuracy / Validation Evidence | Important Deployment Limitations |
|---|---|---|
| **Tier 1 Ground Station (`OpenAQ` / `CPCB OGD`)** | **Direct physical CAAQMS / MPCB / DPCC sensor telemetry** verified within `25 km` (OpenAQ) / `35 km` (OGD) and `<= 6h` freshness | For peri-urban locations without an on-site monitor (e.g., **Vasind** → nearest monitor at Kalyan/Ulhasnagar `~21 km` away), physical readings represent the nearest station (`distance_km` shown prominently). Upstream OpenAQ v3 unit metadata bugs (like Ulhasnagar CO tagged `ppb`) are surfaced transparently rather than guessed |
| **Tier 1 Regional Map / WAQI Feed** | PM₂.₅/PM₁₀ inverted piecewise-linearly from reported US-EPA `iaqi` (`EPA_PM25_BREAKPOINTS`) | Gases omitted (`None`) because US-EPA `iaqi` averaging/units are unverified; single station WAQI PM₂.₅ + PM₁₀ (`<3` pollutants) cannot produce an Official CPCB NAQI |
| **Open-Meteo CAMS / ERA5 (Historical, Trends & Tier 2)** | Global/regional Copernicus CAMS atmospheric reanalysis grid (`hourly` since 2023) | **Gridded model, NOT physical ground monitors.** Captures multi-year seasonal trends (`Winter` vs `Monsoon`) accurately, but smooths hyperlocal road-dust or industrial stack spikes |
| **XGBoost Outdoor PM₂.₅ Forecaster (`v2.0.0`, CAMS/ERA5 grids)** | **Chronological Test (`26,586` hrs):** `+1h MAE 1.58` (RMSE `3.52`, R² `0.987`, Band `96.2%`, Persist `2.26`) \| `+6h MAE 6.14` (Persist `8.60`) \| `+24h MAE 7.89` (Persist `8.50`)<br>**7-City LOCO:** `+1h 1.83` (Persist `2.52`), `+6h 7.81` (Persist `9.89`), **`+24h 9.60` vs Persist `9.55`** (`Vasind` LOCO: `+1h 1.29`, `+6h 6.47`, `+24h 7.27`) | Validated on CAMS/ERA5 reanalysis grids, not multi-year raw CPCB station logs. `+24h` LOCO trails persistence solely when extreme unseen Delhi winter smog (`25.31` vs `22.25`) is held out |
| **Indoor ODE Physics Estimator** | Analytical differential equation conserved to `< 1e-9` | Illustrative scenario model (`±30%` uncertainty band, `V=120 m³`); lacks empirical co-located ESP32 home calibration unless real indoor hardware streams via `/api/iot/indoor` |

---

## 5. Frontend Screens, Routes, Links & API Call Wiring

### 5.1 Actual Screens, URL Routes & Component Navigation Diagram

All routes are normalized in [`routing.js`](frontend/src/utils/routing.js), coordinated in [`App.jsx`](frontend/src/App.jsx), and served behind Nginx SPA fallback (`try_files $uri /index.html` in [`nginx.conf`](nginx/nginx.conf)). Unknown URLs render [`NotFoundPage.jsx`](frontend/src/components/NotFoundPage.jsx), and initial API loading renders [`DashboardSkeleton.jsx`](frontend/src/components/DashboardSkeleton.jsx).

```mermaid
flowchart TD
    MainJSX["main.jsx\n(Wraps App in AuthProvider)"] --> AppJSX["App.jsx\nGlobal Header: Area Search, GPS, Region/Pincode, City Select, Auth"]

    AppJSX -->|"/", "/dashboard", "/index.html"| Tab1["DashboardScreen.jsx\nHero CPCB NAQI, Weather, 6 Pollutants,\n24h/7d/30d History, 48h Curve, XGBoost Forecast,\n2023-2026 Trends, Leaflet Map, Nearby Stations, ML Eval"]
    AppJSX -->|"/routine"| Tab2["RoutineScreen.jsx\nDaily Family Schedule + Exposure Slots +\nPollution-Aware Route Comparison & Map"]
    AppJSX -->|"/indoor"| Tab3["IndoorScreen.jsx\nHousehold Profile Controls, IoT Sensor Card,\n1h ODE Physics Breakdown & Ventilation Windows"]
    AppJSX -->|"/sustainable"| Tab4["SustainableScreen.jsx\nBudget-Tiered Swaps (Free/Low/High)\n+ Interactive Logged-Action Forms"]
    AppJSX -->|"/impact"| Tab5["ImpactScreen.jsx\nAuth-Gated Exposure Delta & CO2e Avoided\nKPIs + Reset Action Logs"]
    AppJSX -->|"/chat"| Tab6["ChatScreen.jsx\nRAG + Gemini AI Chat + Citations + Confidence"]
    AppJSX -->|"/community"| Tab7["CommunityScreen.jsx\nCrowdsourced Hotspot Reporting +\nCommunity vs Official Station Map"]
    AppJSX -->|"Any unknown route (*)"| Tab404["NotFoundPage.jsx\nClean 404 recovery -> Return to Dashboard"]

    AppJSX -.->|"Region / Pincode button"| ModalLoc["LocationPicker.jsx\n6-digit Pincode + Country->State->District->Area"]
    AppJSX -.->|"Sign In / Register button"| ModalAuth["AuthPanel.jsx\nEmail/Password + Google Sign-In"]
    Tab1 -.->|"Loading state"| Skel["DashboardSkeleton.jsx\nPulse skeleton layout"]
    Tab1 -->|"Embeds x2"| MapC["AirQualityMap.jsx"]
    Tab2 & Tab7 -->|"Embeds"| MapC
```

### 5.2 Complete Frontend Screen → Backend API Mapping

| Actual Screen / Modal | User Action / Mount Trigger | Frontend Function (`api.js`) | Backend Endpoint (`main.py`) |
|---|---|---|---|
| **Global Shell (`App.jsx`)** | App mounts | `api.getCities()`, `api.getMlMetrics()`, `api.authMe()` | `GET /api/cities`, `GET /api/ml/metrics`, `GET /api/auth/me` |
| **Global Shell (`App.jsx`)** | City dropdown change, GPS, Search select, Pincode apply, Station click, or Refresh | `api.getAirQuality` or `api.getAirQualityByCoords` + `api.getActionPlan` + (`api.getImpact` if signed in) | `GET /api/air-quality/{city_id}` or `/coords`, `POST /api/action-plan`, `GET /api/impact/{id}` |
| **Area Search (`App.jsx`)** | Typing ≥3 chars / Submit | `api.geocodeArea(q)` | `GET /api/geocode?q=...` |
| **`LocationPicker.jsx`** | Open modal / Enter 6-digit pincode / Apply | `api.getLocationHierarchy()`, `api.lookupPincode(pin)`, `api.resolveLocation(...)` | `GET /api/locations/hierarchy`, `/pincode/{pin}`, `/resolve` |
| **`AuthPanel.jsx`** | Open modal / Email Login / Register / Google / Logout | `api.authGoogleConfig()`, `api.authLogin`, `api.authRegister`, `api.authGoogle`, `api.authLogout` | `GET /api/auth/google/config`, `POST /api/auth/{login,register,google,logout}` |
| **`DashboardScreen.jsx`** | Mounts or `trendLoc` (`lat, lon, name`) / `histDays` / `compareCity` changes | `api.getHistory({ cityId, lat, lon, locationName, days, compareCityId })`<br>`api.getMonthlyTrends({ cityId, lat, lon, locationName })` | `GET /api/air-quality/history`, `GET /api/air-quality/monthly-trends` |
| **`RoutineScreen.jsx`** | Submit route comparison | `api.compareRoutes({ city_id, lat, lon, location_name, distance_km, mode })` | `POST /api/routes/compare` |
| **`IndoorScreen.jsx`** | Toggle fuel/exhaust/purifier/budget/road/window | `handleSaveProfile` → `api.updateProfile` (if signed in) + `api.getActionPlan` | `PUT /api/profile/{id}` (CSRF required), `POST /api/action-plan` |
| **`SustainableScreen.jsx`** | Enter distance/minutes & click Commit | `handleLogAction` → `api.logImpact(payload, cityId)` (updates `ImpactScreen` state) | `POST /api/impact/log` (Auth + CSRF required) |
| **`ImpactScreen.jsx`** | Click Reset Impact | `handleResetImpact` → `api.resetImpact(user.user_id)` | `DELETE /api/impact/{id}` (Auth + CSRF required) |
| **`ChatScreen.jsx`** | Send question / click prompt chip | `api.chat({ city_id, lat, lon, location_name, question, profile })` | `POST /api/chat` |
| **`CommunityScreen.jsx`** | Open tab / Submit hotspot | `api.getCommunity(cityId)`, `api.postCommunity(payload)` | `GET /api/community/{city_id}`, `POST /api/community` (Auth + CSRF required) |

### 5.3 How Every API Call Executes Over the Wire (`api.js` → FastAPI)

1. **`frontend/src/api.js` (`request(path, options)`):** Uses `buildAuthRequestOptions(options)` from [`authSession.js`](frontend/src/utils/authSession.js) to attach `credentials: 'include'` (sends the `HttpOnly` `vayumitra_session` cookie automatically), sets `Content-Type: application/json`, and injects `X-CSRF-Token` from in-memory state on state-changing requests (`POST`/`PUT`/`DELETE`). If a protected call returns `401`, `unauthorizedHandler` clears stale client session state cleanly.
2. **Nginx Reverse Proxy ([`nginx.conf`](nginx/nginx.conf)):** Requests go to same-origin `/api/...`; Nginx strips rate surges (`20 req/s burst=30`) and forwards `X-Forwarded-For` / `X-Real-IP` to `http://backend:8000`.
3. **FastAPI Middleware Stack ([`main.py`](backend/app/main.py)):** Applies `GZipMiddleware`, `TrustedHostMiddleware`, `ProxyHeadersMiddleware`, `CORSMiddleware`, per-IP sliding/fixed-window rate limiting (`120/min` standard, `15/min` chat, `10/min` `?refresh=true`), and attaches security headers + `X-Process-Time-Ms`.
4. **Cross-Screen Synchronization (`App.jsx`):** Changing City, Search, GPS, Region/Pincode, Map Station, or Indoor Household Settings updates `aq`, `profile`, `plan`, and `impact` together in `App.jsx` so **all 7 tabs stay synchronized** to the exact same selected location and household state without redundant reloads.

---

## 6. Exact Location & Live GPS Accuracy Semantics

### 6.1 Selected Coordinates (`lat, lon`) vs. Nearest Physical Station

| App Output | Coordinate Source Used | Real-World Behavior & Interpretation |
|---|---|---|
| **Weather, 48h Curve, XGBoost Forecast (`+1h/+6h/+24h`), 24h/7d/30d History, 2023–2026 Trends** | **Exact selected location (`liveCoords` / `aq.latitude, aq.longitude`)** via `resolveTrendLocation` | Always reflects the chosen city, searched locality, pincode, or live GPS coordinates (e.g., **Vasind `19.4063, 73.261`**) rather than drifting to a distant monitoring station's coordinates (unless the user explicitly clicks a station pin on the map). Sourced from Open-Meteo CAMS/ERA5 atmospheric grid (`~10–40 km` resolution). |
| **Live Physical CPCB NAQI & Pollutants** | **Nearest fresh (`<= 6h`) station within `25–35 km`** | Because physical monitoring stations do not exist in every town/ward, towns without an on-site station display the nearest valid ground monitor (e.g., Kalyan `21.14 km` or Ulhasnagar `21.79 km` for Vasind) with `distance_km` shown prominently. If no fresh ground station exists within `35 km`, switches transparently to `Model Estimate (CAMS)`. |
| **Breadcrumb & Locality Labels** | **Selected coords → OSM Nominatim `/reverse`** (`2.5s` timeout) | Resolves `Country > State > District > Taluka > Area > Pincode` cleanly; falls back to `"Live Location (lat, lon)"` if Nominatim times out. |

### 6.2 Browser Live GPS Accuracy & Device Differences
- **Mobile phones (with hardware GPS):** Accurate within `~10–50 m` (`enableHighAccuracy: true` in [`App.jsx`](frontend/src/App.jsx)).
- **Desktop / laptop browsers (without GPS chips):** Browsers estimate location using **Wi-Fi / ISP IP geolocation**, which may be `2–15 km` off depending on the ISP node. For exact locality accuracy on desktop, use **Area Search** or **Region / Pincode** (e.g., `421601`).
- **Denied GPS permission:** Falls back gracefully to the default city without breaking UI load.

### 6.3 Location-Scoping, Cache Precision & Upstream Caveats
1. **Staleness & sensor-lag independence:** Individual sensors `> 6h` old are dropped; live pollutants on the same station may report slightly staggered timestamps (e.g., `PM10` updated 75 minutes before gas sensors).
2. **Upstream unit metadata anomalies:** Any OpenAQ sensor with unknown/missing unit tags returns `N/A` (`unverified_unit`); low-magnitude `"ppb"` CO feeds are converted faithfully at 4 decimals (`ppb -> mg/m³`) with `Raw feed` provenance and a data-quality flag rather than heuristic scaling.
3. **`Community` & `Impact` coordinate resolution:** Both `GET /api/impact/{profile_id}` / `POST /api/impact/log` and `GET /api/community/{city_id}` / `POST /api/community` accept `lat`, `lon`, and `location_name`. Impact summaries resolve exposure baselines against exact `(lat, lon)` when provided; Community submissions persist `latitude`, `longitude`, and `location_name` and filter nearby reports within `35 km` (without mixing unrelated preset cities like Mumbai into custom GPS locations such as Nagpur). Legacy coordinate-less community rows still match preset city centers within `35 km`.
4. **Uniform coordinate cache buckets (`~110 m` grid):** Live overview (`aq:coords:v4:*`, `600s` TTL; bypassed via **Refresh**), Historical (`aq:hist:v2:*`, `1800s`), and Monthly Trends (`aq:monthly:v3:*`, `21600s`) all bucket coordinates at 3 decimal places (`~110 m` resolution).

---

## 7. Production Deployment Requirements Summary

- **Option A — Single-Container PaaS / Low-RAM Deploy (Recommended for Low-Spec Laptops & Render/Railway/Fly):** Root [`Dockerfile`](Dockerfile) builds `frontend/dist` (`node:22-alpine`) into a single `python:3.12-slim` image with `SERVE_SPA_STATIC=true`, serving both `/api/*` and React SPA routes on `${PORT:-8000}` from one same-origin URL (minimal RAM, zero CORS split-domain cookie issues). Ready-to-use Render Blueprint provided in [`render.yaml`](render.yaml).
- **Option B — Two-Container VPS Stack ([`docker-compose.yml`](docker-compose.yml)):** `backend` (`python:3.12-slim` + `libgomp1`, [`requirements.txt`](backend/requirements.txt) incl. `xgboost-cpu==3.4.1` & `argon2-cffi`, `UVICORN_WORKERS=1` for SQLite WAL safety) + `web` (`node:22-alpine` → `nginx:1.27-alpine` on port `80`).
- **Mounted Directories (Compose / Persistent Disk):** `./data:/app/data` (`rw` for SQLite `urban_aq.db`) and `./ml_artifacts:/app/ml_artifacts:ro` (`pm25_forecaster.joblib`, `forecaster_metrics.json`, etc.).
- **Note on Gitignored Artifacts ([`.gitignore`](.gitignore)):** `.joblib` models and `.db` files are excluded from Git by default; copy `ml_artifacts/` onto your target server (or attach persistent storage) so live forecasts run XGBoost instead of CAMS fallback.
- **Startup Validation vs. Warnings Under `APP_ENV=production` ([`main.py`](backend/app/main.py)):**
  - **Aborts startup (`RuntimeError` — fail-closed):**
    1. `SESSION_COOKIE_SAMESITE=none` without `SESSION_COOKIE_SECURE=true`.
    2. `ENABLE_IOT_INGESTION=true` with an empty `IOT_DEVICE_TOKEN`.
    3. `ALLOWED_FRONTEND_ORIGINS` set to `"*"` while `FRONTEND_ORIGIN` is empty (note: individual wildcard `*` entries are skipped with a warning because `allow_credentials=True`; if `FRONTEND_ORIGIN` is configured, startup continues).
  - **Logs startup warnings only (startup continues):**
    1. `SESSION_COOKIE_SECURE=false` with `SameSite=lax` (intended solely for local HTTP Docker previews, not public HTTPS).
    2. `ALLOWED_HOSTS="*"` (recommended to restrict to explicit hostnames in public deployments, though not blocked at startup).
- **Multi-Worker Scaling:** Keep `UVICORN_WORKERS=1` with SQLite; increase workers only when backed by external **PostgreSQL** (`DATABASE_URL`) and **Redis** (`REDIS_URL`).
