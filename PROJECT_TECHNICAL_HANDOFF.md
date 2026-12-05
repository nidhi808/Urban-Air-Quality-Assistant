# Urban Air Quality Assistant (`VayuMitra`) — Technical Handoff & Codebase Intelligence Report

**Initial Baseline:** `2026-11-27` | **Updated:** `2026-12-05` (Reflects Milestone 1 WP1–WP4, Milestone 2 WP5–WP12 Data-Integrity Fixes, Docker CPU deployment verification, and Google Identity Services Sign-In)  
**Target Workspace:** `Urban-Air-Quality-Assistant` (`VayuMitra`)  
**Purpose:** Evidence-based architectural, mathematical, scientific, and engineering handoff for independent code review. Every symbol, route, metric, and file status below is verified directly against repository source files, tests, and Docker runtime checks.

---

## 1. Repository Inventory

### 1.1 Directory and File Tree (Excluding `.venv/`, `node_modules/`, `__pycache__/`, `.pytest_cache/`, `frontend/dist/`)

```text
Urban-Air-Quality-Assistant/
├── .dockerignore                 # Excludes .env, .venv, backend/tests, backend/wheels, data/*.db, node_modules, .git
├── .env                          # Local runtime secrets/config (NOT read or committed per security policy)
├── .env.example                  # Documented environment variable template (incl. GOOGLE_CLIENT_ID)
├── .gitignore                    # Ignores .env, .venv, dist, *.db*, data/processed, ml_artifacts/*.joblib (un-ignores forecaster_metrics.json)
├── DOCKER_AND_KALI_IMPLEMENTATION_GUIDE.md # Detailed Docker, Google Sign-In, SQLite, Mermaid & Kali WSL2 guide
├── LICENSE                       # Project license text
├── PROJECT_PLAN.md               # Design/planning specification document (planning doc, not runtime code)
├── PROJECT_TECHNICAL_HANDOFF.md  # This technical handoff report
├── README.md                     # Detailed project overview, Mermaid architecture, ML benchmarks & setup guide
├── docker-compose.yml            # Multi-service container definition: backend (:8000) + web/nginx (:80)
├── backend/
│   ├── Dockerfile                # Python 3.12-slim + libgomp1 + non-root appuser + UVICORN_WORKERS=1 + quoted CMD
│   ├── requirements.txt          # Production pip deps (16 entries incl. xgboost-cpu==3.4.1 & argon2-cffi>=23.1.0; excludes pytest)
│   ├── requirements-dev.txt      # Dev dependencies (-r requirements.txt + pytest>=8.3.0)
│   ├── app/
│   │   ├── __init__.py           # Package docstring marker
│   │   ├── auth.py               # Argon2id password hashing, SHA-256 session cookies, CSRF tokens, Google ID token verification
│   │   ├── cache.py              # L1 in-process TTLCache + L2 Redis async cache (with TTLCache fallback & cooldown reconnect)
│   │   ├── circuit_breaker.py    # Per-provider failure counter & 120s cooldown circuit breaker
│   │   ├── config.py             # 7 hardcoded CityConfig presets + Pydantic Settings (.env loader incl. GOOGLE_CLIENT_ID)
│   │   ├── http_pool.py          # Shared httpx.AsyncClient connection pool (HTTP/1.1, max 100 conns)
│   │   ├── location_hierarchy.py # Curated Country->State->District->Taluka->Area tree + India Post & Nominatim resolvers
│   │   ├── main.py               # FastAPI app, lifespan warmer, security/rate-limit middleware, 28 HTTP endpoints
│   │   ├── rate_limit.py         # Fixed-window Redis (or in-memory dict) per-IP rate limiter + proxy IP extractor
│   │   ├── schemas.py            # All Pydantic v2 request/response models & enums (incl. Auth & GoogleAuth schemas)
│   │   ├── data_providers/
│   │   │   ├── aggregator.py     # 3-tier AQI cascade, station pooling, WHO 24h ratio, SQLite observation logger
│   │   │   ├── cpcb_ogd_client.py# data.gov.in OGD CPCB real-time station client
│   │   │   ├── open_meteo_client.py # Open-Meteo CAMS AQ + Weather forecast, history (24h/7d/30d), 2023-2026 YTD trends
│   │   │   ├── openaq_client.py  # OpenAQ v3 locations, per-sensor 6h freshness gate, ppb->ug/m3 conv, 24h rolling PM avg
│   │   │   ├── validator.py      # Haversine distance, IST timestamp parsing, freshness grading, physical bounds validator
│   │   │   └── waqi_client.py    # WAQI / AQICN station feed & 0.80-deg bounding box regional station fetcher
│   │   ├── db/
│   │   │   └── database.py       # SQLAlchemy ORM models (8 tables), SQLite WAL setup, additive migrations, CRUD helpers
│   │   ├── engines/
│   │   │   ├── exposure.py       # Deterministic slot exposure: C * t * activity * (1 - mask_eff) * env_mult
│   │   │   ├── impact.py         # CO2e avoided & exposure-hours delta from logged actions
│   │   │   ├── indoor_advisor.py # Single-zone mass-balance ODE indoor scenario estimator & recommendations
│   │   │   ├── naqi.py           # Official India CPCB NAQI sub-index piecewise breakpoints & min-pollutant rules
│   │   │   ├── route_scorer.py   # Synthetic 3-route time+exposure comparison (Arterial vs Secondary vs Metro)
│   │   │   ├── routine_planner.py# Multi-member daily schedule optimizer & default Mumbai household factory
│   │   │   └── sustainability.py # 8 budget-tiered actions separating exposure vs CO2e emission reductions
│   │   ├── ml/
│   │   │   ├── features.py       # Unified 28 causal temporal/lag/delta/weather features (`build_forecast_features`)
│   │   │   ├── indoor_model.py   # Legacy synthetic indoor ML removed; returns transparent physics estimator metadata
│   │   │   ├── predictor.py      # Outdoor ML runtime inference (+1h/+6h/+24h) + CAMS/stagnation fallback
│   │   │   └── train_forecaster.py # v2.0.0 multi-year (2024-2026) trainer, Chronological & 7-city LOCO validator
│   │   └── rag/
│   │       ├── assistant.py      # Gemini SDK (threadpool) + deterministic fallback response builder & response cache
│   │       ├── retriever.py      # TF-IDF cosine retriever + keyword topic boost (+0.15) over 10 JSON docs
│   │       └── knowledge_base/
│   │           └── scientific_corpus.json # 10 curated WHO/CPCB/CEEW/IPCC/research knowledge chunks
│   ├── eval/
│   │   └── ab_benchmark.py       # Standalone CLI comparison: Generic AQI vs Personalized Action Plan
│   └── tests/                    # 11 pytest suites (83 tests total: WP1–WP11, auth, Google Sign-In, physics, RAG, ML)
│       ├── test_core.py
│       ├── test_fallback_math.py
│       ├── test_milestone1_wp1.py
│       ├── test_milestone1_wp3.py
│       ├── test_milestone1_wp4.py
│       ├── test_milestone2_wp5.py
│       ├── test_milestone2_wp6.py
│       ├── test_milestone2_wp7.py
│       ├── test_milestone2_wp10.py
│       ├── test_milestone2_wp11.py
│       └── test_predictor_observability.py
├── data/
│   ├── urban_aq.db               # SQLite database (plus .db-shm & .db-wal WAL files)
│   ├── processed/
│   │   ├── outdoor_5cities_hourly.csv           # Legacy v1 training dataset (180d May-Nov 2026, 30,408 rows)
│   │   └── outdoor_7cities_multiyear_hourly.csv # Active v2 multi-year CAMS/ERA5 dataset (177,576 raw rows)
│   └── survey/
│       └── household_survey_schema.json # Schema + 3 seed scenarios used ONLY by `backend/eval/ab_benchmark.py`
├── frontend/
│   ├── Dockerfile                # Node 22 build -> Nginx 1.27 Alpine static server
│   ├── index.html                # HTML shell mounting React root (`VayuMitra`)
│   ├── package.json              # React 19, Vite 6, Tailwind v4, Recharts, Leaflet, Lucide
│   ├── package-lock.json         # Lockfile (98,446 bytes)
│   ├── vite.config.js            # Dev proxy `/api` -> `http://127.0.0.1:8000`
│   └── src/
│       ├── App.jsx               # Root shell: 7 tabs, GPS detection, search, city selector, LocationPicker, AuthPanel
│       ├── api.js                # Fetch client wrapping all 28 backend API endpoints with CSRF & cookie credentials
│       ├── index.css             # Tailwind v4 import + keyframe animations
│       ├── main.jsx              # ReactDOM root entrypoint wrapped in AuthProvider
│       ├── context/
│       │   └── AuthContext.jsx   # Session state, CSRF token memory binding, login/register/Google/logout actions
│       ├── utils/                # Client helpers + Node test suites (authSession, forecastIdentity, routeComparisonView, sustainableActionPayload)
│       └── components/
│           ├── AirQualityMap.jsx # Leaflet map, Google/OSM tiles, CSS dark filter, 7.5km/3.2km halo circles, wind lines
│           ├── AqiBadge.jsx      # NAQI category pill & FreshnessBadge components
│           ├── AuthPanel.jsx     # Sign-In / Register modal + Google Identity Services Sign-In button
│           ├── ChatScreen.jsx    # GenAI Assistant chat tab + citation cards
│           ├── CommunityScreen.jsx # Neighbourhood hotspot form, verified reference banner & Leaflet overlay
│           ├── DashboardScreen.jsx # Hero NAQI, weather, 6 pollutant cards, 24h/7d/30d history, 48h curve, 2023-2026 trends, map, ML cards
│           ├── ImpactScreen.jsx  # Personal exposure change & CO2e KPI cards + reset button
│           ├── IndoorScreen.jsx  # Household profile form, optional IoT PM2.5 input, ODE physics breakdown UI
│           ├── LocationPicker.jsx# Modal: 6-digit Indian pincode lookup + cascading Country->State->District->Taluka->Area->Pincode
│           ├── RoutineScreen.jsx # Multi-member daily plans + route comparison form + corridor map
│           └── SustainableScreen.jsx # Tier-filtered action catalog + interactive/typed action logger
├── ml_artifacts/
│   ├── forecaster_metrics.json          # Active v2.0.0 validation JSON + preserved v1 benchmark (14,817 bytes)
│   ├── indoor_estimator_meta.json       # Transparent indoor physics metadata (zero ML R2/MAE, 1,173 bytes)
│   ├── pm25_forecaster.joblib           # Active v2.0.0 pickled XGBoost delta models (2,176,132 bytes)
│   └── pm25_forecaster_v1_backup.joblib # Preserved v1.0.0 pickled Ridge models (4,141 bytes)
└── nginx/
    └── nginx.conf                # Nginx reverse proxy (`/api/` -> `backend:8000`, rate limit 20r/s, SPA fallback)
```

*(Note: Uncommitted/local heavy directories excluded from the tree above are `.venv/`, `frontend/node_modules/`, `frontend/dist/`, `__pycache__/`, and `.pytest_cache/`.)*

### 1.2 Detailed File Inventory

| File Path | Responsibility | Important Classes / Functions | Inputs | Outputs | Dependencies | Callers | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `backend/app/main.py` | FastAPI entrypoint, middleware, lifespan cache warming, 17 HTTP routes | `lifespan`, `security_ratelimit_and_timing_middleware`, `_load_ml_metrics`, `_resolve_aq`, 17 route handlers | HTTP requests, query/body params | JSON responses, timing/security/ratelimit headers | `fastapi`, `uvicorn`, `app.*` | Uvicorn ASGI server, Vite proxy, Nginx | Active |
| `backend/app/config.py` | Preset city metadata (7 Indian cities) & env settings | `CityConfig`, `CITIES`, `Settings`, `get_settings` | `.env` file / env vars | Immutable city configs, `Settings` singleton | `pydantic_settings`, `dataclasses` | `main`, `aggregator`, `cache`, `assistant`, `database`, `train_forecaster`, `sustainability`, `indoor_model`, `predictor` | Active (`enable_iot_ingestion`, `iot_device_token` unused in auth) |
| `backend/app/schemas.py` | Pydantic v2 domain models & enums | `FreshnessStatus`, `DataSourceTier`, `BudgetTier`, `FamilyRole`, `PollutantSet`, `WeatherSnapshot`, `AirQualityOverview`, `IndoorAssessment`, `HouseholdProfile`, `CleanAirActionPlan`, `MLForecastSummary`, `ImpactSummary`, `ChatResponse`, etc. | Raw dicts / API payloads | Validated typed models & JSON schemas | `pydantic`, `enum` | Almost all backend modules | Active |
| `backend/app/cache.py` | L1 (`TTLCache`, 60s) + L2 (`Redis` or 600s `TTLCache`) async cache | `_get_redis`, `cache_get`, `cache_set`, `cache_status`, `close_redis` | Cache key, string payload, TTL | Cached string or `None`, status string | `cachetools`, `redis.asyncio` | `aggregator`, `open_meteo_client`, `location_hierarchy`, `assistant`, `rate_limit`, `main` | Active (`_REDIS_FAILED` permanently latches on first failure) |
| `backend/app/circuit_breaker.py` | Trips after 3 failures (or 1 on HTTP 429) for 120s per provider | `ProviderState`, `CircuitBreakerRegistry`, `CIRCUITS` | Provider key (`openaq`, `waqi`, `cpcb_ogd`, `open_meteo`) | Bool `allow()`, state snapshot dict | `time`, `dataclasses` | `aggregator`, `main` (`/api/health`) | Active |
| `backend/app/http_pool.py` | Singleton pooled `httpx.AsyncClient` | `get_http_client`, `close_http_client` | None | Shared `AsyncClient` (`timeout=10s`, `max_connections=100`) | `httpx` | `openaq_client`, `cpcb_ogd_client`, `waqi_client`, `open_meteo_client`, `location_hierarchy`, `main` | Active |
| `backend/app/rate_limit.py` | Per-IP fixed-window rate limiting + proxy IP extraction | `extract_client_ip`, `check_rate_limit` | `Request`, IP, bucket, limit | `(allowed, remaining, retry_after)` | `fastapi`, `app.cache` | `main.py` middleware | Active |
| `backend/app/location_hierarchy.py` | Hierarchical India location tree, India Post pincode API, Nominatim geocoder | `INDIA_HIERARCHY`, `geocode_hierarchical_location`, `lookup_india_pincode` | Pincode (`6` digits) or hierarchy strings | Area lists + `(lat, lon)` coordinates | `app.cache`, `app.http_pool` | `main.py` (`/api/locations/*`) | Active |
| `backend/app/data_providers/validator.py` | Distance calc, IST datetime parser, freshness classifier, range validator | `haversine_km`, `parse_timestamp_ist`, `classify_freshness`, `validate_pollutants`, `PHYSICAL_LIMITS` | Coords, timestamps, raw pollutant dict | `(PollutantSet, flags)`, `(FreshnessStatus, age_min)` | `math`, `datetime`, `schemas` | All data provider clients | Active |
| `backend/app/data_providers/openaq_client.py` | OpenAQ v3 fetcher: `limit=60` in 25km radius, 6h sensor gate, `ppb`->`ug/m3`, 24h rolling PM mean | `_convert_units`, `_fetch_sensor_24h_mean`, `fetch_openaq_nearby_stations`, `fetch_openaq_nearest_station` | `(lat, lon)`, `api_key` | List of `(StationMetadata, PollutantSet, ts, FreshnessStatus, age, flags)` | `asyncio`, `validator`, `http_pool` | `aggregator.py` | Active |
| `backend/app/data_providers/cpcb_ogd_client.py` | `api.data.gov.in` CPCB real-time resource client | `fetch_cpcb_ogd_stations`, `fetch_cpcb_ogd_station` | `city_name`, `(lat, lon)`, `api_key` | Candidate station tuples sorted by distance | `validator`, `http_pool` | `aggregator.py` | Active |
| `backend/app/data_providers/waqi_client.py` | WAQI nearest station + `0.80°` bounding-box corridor scan | `_epa_aqi_to_conc`, `fetch_waqi_station`, `fetch_waqi_regional_bounds` | `(lat, lon)`, `api_key` | Ground candidate + up to 25 regional summaries | `validator`, `naqi`, `http_pool` | `aggregator.py` | Active (gaseous WAQI units bug noted in §13) |
| `backend/app/data_providers/open_meteo_client.py` | Open-Meteo CAMS AQ & weather context, history, 2023–2026 YTD monthly trends | `assess_inversion_risk`, `fetch_open_meteo_context`, `fetch_open_meteo_history`, `fetch_open_meteo_monthly_trends` | `(lat, lon)`, `days` | `PollutantSet`, `WeatherSnapshot`, `HourlyForecastPoint[]`, trends | `validator`, `naqi`, `cache`, `http_pool` | `aggregator`, `main` | Active |
| `backend/app/data_providers/aggregator.py` | Pools CPCB+OpenAQ+WAQI stations, CAMS fallback, computes NAQI, WHO 24h ratio, logs SQLite obs | `_build_alerts`, `_fetch_overview`, `get_city_air_quality`, `get_air_quality_by_coords`, `warm_city_caches` | City ID or `(lat, lon)` + hierarchy | `AirQualityOverview` (cached 600s) | All 4 providers, `naqi`, `predictor`, `database`, `cache`, `circuit_breaker` | `main.py` | Active |
| `backend/app/db/database.py` | SQLAlchemy ORM schema, SQLite WAL engine, CRUD persistence | `ProfileRow`, `ActionLogRow`, `CommunityReportRow`, `IoTIndoorRow`, `HistoricalObservationRow`, `init_db`, CRUD helpers | Domain models / dicts | Persistent SQLite/PostgreSQL rows | `sqlalchemy`, `config`, `schemas` | `main`, `aggregator` | Active |
| `backend/app/engines/naqi.py` | Official CPCB NAQI piecewise-linear calculator (`>=3` pollutants incl. PM2.5/PM10) | `CPCB_BREAKPOINTS`, `naqi_category`, `compute_sub_index`, `compute_cpcb_naqi` | Pollutant concentration dict | `(aqi, category, prominent, sub_indices, note)` | Builtins only | `aggregator`, `waqi_client`, `open_meteo_client`, `predictor`, `train_forecaster`, `test_core` | Active |
| `backend/app/engines/indoor_advisor.py` | Single-zone ODE mass-balance indoor estimator + household recommendations | `_validate_finite_non_negative`, `_solve_analytical_ode`, `solve_mass_balance_scenario`, `assess_indoor_air`, `estimate_indoor_pm25`, `find_best_ventilation_windows` | `outdoor_pm25`, `HouseholdProfile`, optional `measured_indoor_pm25` & overrides | `IndoorAssessment`, ODE breakdown dict | `math`, `schemas` | `routine_planner`, `test_core` | Active |
| `backend/app/engines/exposure.py` | Slot-weighted relative exposure calculator | `ACTIVITY_FACTORS`, `MASK_EFFICIENCY`, `COMMUTE_EXPOSURE_MULTIPLIER`, `compute_slot_exposure`, `sum_exposure` | PM2.5, duration, intensity, mask, multiplier | Float relative exposure (`ug-hr/m3 equiv.`) | `schemas` | `routine_planner`, `test_core` | Active |
| `backend/app/engines/routine_planner.py` | Multi-member daily schedule optimizer & action plan assembler | `default_mumbai_family`, `_hourly_pm25_lookup`, `_plan_for_member`, `generate_clean_air_action_plan` | `AirQualityOverview`, `HouseholdProfile`, `measured_indoor_pm25` | `CleanAirActionPlan` | `exposure`, `indoor_advisor`, `sustainability`, `schemas` | `main`, `eval/ab_benchmark` | Active |
| `backend/app/engines/route_scorer.py` | Compares 3 synthetic route corridors by `alpha*T + beta*E` | `evaluate_routes` | `RouteOptionRequest`, `current_pm25` | `List[RouteComparison]` sorted by score | `impact`, `schemas` | `main`, `test_core` | Active (Synthetic multipliers, no real GIS road graph) |
| `backend/app/engines/sustainability.py` | 8 budget-tiered exposure/CO2e actions | `build_sustainable_catalog` | `HouseholdProfile`, `city_id` | `List[SustainableActionItem]` | `config`, `schemas` | `routine_planner` | Active |
| `backend/app/engines/impact.py` | Aggregates logged actions into avoided CO2e & mitigated hours | `EMISSION_FACTORS_KG_PER_PKM`, `compute_impact_summary` | `List[ActionLogInput]`, exposures | `ImpactSummary` (blank if `logs` empty) | `schemas` | `main`, `test_core` | Active |
| `backend/app/ml/features.py` | Unified 28 causal feature builder shared between training & inference | `FEATURE_COLUMNS`, `build_forecast_features` | Hourly DataFrame (`timestamp`, `pm25`, weather cols) | Featured DataFrame (+ optional `target_pm25_h` / `target_delta_h`) | `numpy`, `pandas` | `train_forecaster`, `predictor`, `test_core` | Active |
| `backend/app/ml/train_forecaster.py` | Multi-year (2024–2026) trainer, Chronological & 7-city LOCO validator | `fetch_city_history`, `_eval_metrics`, `_make_candidates`, `_predict_with_mode`, `train_and_save` | Open-Meteo archives or cached CSV | `pm25_forecaster.joblib`, `forecaster_metrics.json`, `v1_backup` | `httpx`, `joblib`, `pandas`, `numpy`, `sklearn`, `xgboost`, `features`, `naqi` | CLI (`python -m app.ml.train_forecaster`), manual LOCO test | Active (Training CLI only) |
| `backend/app/ml/predictor.py` | Loads v2 XGBoost delta joblib, prepares identical CAMS features, predicts +1h/+6h/+24h | `_pm25_band`, `predict_pm25_horizons` | `city_id`, `current_pm25`, `WeatherSnapshot`, `HourlyForecastPoint[]` | `MLForecastSummary` (with provenance & timestamp) | `joblib`, `pandas`, `features`, `naqi`, `schemas` | `aggregator.py` | Active |
| `backend/app/ml/indoor_model.py` | Replaced synthetic indoor ML; serves transparent physics metadata | `get_indoor_estimator_metadata`, `write_indoor_metadata` | None | Dict / `indoor_estimator_meta.json` | `config`, `json` | `main.py` (`/api/ml/metrics`) | Active (Metadata only; zero ML training) |
| `backend/app/rag/retriever.py` | TF-IDF + keyword topic boost retriever over 10 JSON docs | `ScientificRetriever`, `get_retriever` | Query string, `top_k=3` | Top `k` JSON dicts | `sklearn.feature_extraction.text`, `re` | `assistant.py`, `main.py`, `test_core` | Active |
| `backend/app/rag/assistant.py` | Caches chat responses (`180s`), calls Gemini SDK or deterministic fallback | `_format_citations`, `_deterministic_grounded_reply`, `_call_gemini_sync`, `answer_clean_air_question` | Question, `aq`, `plan`, `profile` | `ChatResponse` with citations & disclaimer | `google.genai`, `cache`, `retriever`, `config` | `main.py` (`/api/chat`) | Active |
| `backend/app/rag/knowledge_base/scientific_corpus.json` | 10 curated clean-air guidelines & papers | JSON array (`document_id`, `content`, etc.) | Read at startup | Knowledge chunks | Static JSON | `retriever.py` | Active |
| `backend/eval/ab_benchmark.py` | CLI comparing Generic AQI vs Personalized Plan on 3 survey scenarios | `generic_aqi_system`, `run_benchmark` | `household_survey_schema.json` | Console text benchmark | `routine_planner`, `schemas`, `config` | Manual CLI only | Offline Eval Script |
| `backend/tests/test_core.py` | 14 unit, physics conservation, unit conversion & FastAPI endpoint tests | 14 `test_*` functions | Mock HTTP / synthetic frames / `TestClient` | Pass/fail assertions | `pytest`, `fastapi.testclient`, `decimal`, `pandas`, `unittest.mock` | `pytest` CLI | Active |
| `frontend/src/api.js` | Fetch wrapper for all 17 backend routes | `request`, `api` object | Params / JSON payloads | Parsed JSON promises | Browser `fetch` | `App`, `DashboardScreen`, `RoutineScreen`, `IndoorScreen`, `ChatScreen`, `CommunityScreen`, `LocationPicker` | Active |
| `frontend/src/App.jsx` | App state hub, 7-tab switcher, GPS geo, Nominatim autocomplete, LocationPicker host | `App`, `loadCityBundle`, handlers | Browser GPS / user interactions | Fetches city/coords bundle -> passes props to screens | `api`, all screen components | `main.jsx` | Active |
| `frontend/src/components/DashboardScreen.jsx` | Main AQI hero card, WHO 24h comparison, pollutants, history, 48h curve, 2023–2026 YTD trends, map, ML/Physics cards | `DashboardScreen`, `getHeroTheme`, `getPollutantStripe` | `aq`, `cityId`, `mlMetrics`, `liveCoords`, handlers | Fetches `/history` & `/monthly-trends`; renders charts/cards | `recharts`, `api`, `AirQualityMap`, `AqiBadge` | `App.jsx` | Active |
| `frontend/src/components/IndoorScreen.jsx` | Household form, optional IoT PM2.5 (`min="0"`), measured vs predicted cards, separated ODE breakdown | `IndoorScreen` | `profile`, `plan`, callbacks | Saves profile / posts IoT reading -> refreshes plan | `api` | `App.jsx` | Active |
| `frontend/src/components/RoutineScreen.jsx` | Multi-member daily plans + 3-route comparison form + corridor map | `RoutineScreen`, `handleCompareRoutes` | `plan`, `cityId`, `liveCoords` | Calls `/api/routes/compare`, plots static polyline offsets | `api`, `AirQualityMap` | `App.jsx` | Active (Synthetic route geometry) |
| `frontend/src/components/SustainableScreen.jsx` | Tier-filtered sustainable catalog + action commit button | `SustainableScreen`, `handleCommit` | `plan`, `onLogAction` | Logs hardcoded `petrol_car->metro, 10km` action | `lucide-react` | `App.jsx` | Active (Hardcoded action payload) |
| `frontend/src/components/ImpactScreen.jsx` | Renders exposure change & CO2e avoided metrics (`--` until logged) + reset | `ImpactScreen` | `impact`, `onResetImpact` | Display cards & reset trigger | `lucide-react` | `App.jsx` | Active |
| `frontend/src/components/ChatScreen.jsx` | AI assistant single-turn QA UI with citations & Gemini/rule badge | `ChatScreen`, `ask` | `cityId`, `profile`, `liveCoords` | Calls `/api/chat`, appends local UI history | `api` | `App.jsx` | Active |
| `frontend/src/components/CommunityScreen.jsx` | Crowdsourced hotspot submission + verified reference + joint map | `CommunityScreen`, `load`, `submitReport` | `cityId`, `aq`, `liveCoords` | `GET/POST /api/community`, deterministic jitter map pins | `api`, `AirQualityMap` | `App.jsx` | Active |
| `frontend/src/components/AirQualityMap.jsx` | Reusable Leaflet map with Google/OSM tiles, halo circles, wind lines | `AirQualityMap`, `RecenterMap`, `getAqiBadgeColor`, `makeNumberedIcon` | `center`, `markers`, `polylines`, flags | Interactive pan/zoom Leaflet canvas | `leaflet`, `react-leaflet` | `DashboardScreen`, `RoutineScreen`, `CommunityScreen` | Active |
| `frontend/src/components/LocationPicker.jsx` | Modal: 6-digit Indian Pincode autofill + cascading 6-level selector | `LocationPicker`, `handlePincodeLookup`, `handleConfirm` | `isOpen`, callbacks | Calls `/api/locations/*`, applies `{lat, lon, hierarchy}` | `api` | `App.jsx` | Active |
| `frontend/src/components/AqiBadge.jsx` | Reusable NAQI & freshness pill components | `NaqiBadge`, `FreshnessBadge` | `category`, `freshness`, `sourceTier` | Styled pill `<span>` | React | `DashboardScreen` (imported, `NaqiBadge` & `FreshnessBadge` largely inline/legacy; check usage) | Partial (`AqiBadge.jsx` imported on `DashboardScreen.jsx:32`, check active JSX usage!) |

### 1.3 Startup Sequence, Generated Artifacts, Backups & Unused / Legacy Files
- **Backend Startup Sequence (`backend/app/main.py`):** Uvicorn loads `app.main:app` → registers `GZipMiddleware`, `TrustedHostMiddleware`, `ProxyHeadersMiddleware`, `CORSMiddleware`, and `@app.middleware("http")` → runs `lifespan()` async context (`database.init_db()`, seeds `"default_mumbai_family"` if absent, warms `_load_ml_metrics()`, initializes `ScientificRetriever()` TF-IDF index synchronously, launches `asyncio.create_task(warm_city_caches())` in background to populate all 7 preset cities).
- **Frontend Startup Sequence (`frontend/src/main.jsx` -> `App.jsx`):** `App` runs `useEffect` on mount → concurrently requests `GET /api/cities`, `GET /api/ml/metrics`, and invokes `navigator.geolocation.getCurrentPosition()` (`timeout: 6000ms`, `enableHighAccuracy: true`) → fetches overview (`/api/air-quality/coords` or `/api/air-quality/{cityId}`) + `/api/profile/default_mumbai_family` → then concurrently requests `/api/action-plan` and `/api/impact/{profile_id}` → `DashboardScreen` mounts and triggers `/api/air-quality/history` and `/api/air-quality/monthly-trends`.
- **Legacy / Backup / Static / Unused Files Identified:**
  - `data/processed/outdoor_5cities_hourly.csv` (1.28 MB): Legacy v1 180-day CSV; no longer read at runtime.
  - `ml_artifacts/pm25_forecaster_v1_backup.joblib` (4.14 KB): Intentionally preserved backup of v1.0.0 `Ridge` model.
  - `data/survey/household_survey_schema.json`: Used only by offline script `backend/eval/ab_benchmark.py`.
  - `backend/app/config.py:114-115` (`enable_iot_ingestion`, `iot_device_token`) & `.env.example` (`CDS_API_KEY`, `CDS_API_URL`, `MQTT_BROKER_URL`): Defined in config/template, **zero runtime references** in `main.py` or IoT handlers.
  - `frontend/src/components/AqiBadge.jsx`: Imported in `DashboardScreen.jsx:32`, and inspection shows `DashboardScreen.jsx` renders its own inline hero/card pills rather than calling `<NaqiBadge>`/`<FreshnessBadge>` in JSX.
  - `ml_artifacts/dalton_indoor_rf.joblib` & `dalton_metrics.json` & `data/processed/indoor_dalton_calibrated.csv`: **Deleted** in prior cleanup; replaced by `ml_artifacts/indoor_estimator_meta.json`.

---

## 2. Complete System Architecture

### 2.1 Layer Overview
- **Frontend Architecture:** Single-page React 19 + Vite 6 + Tailwind CSS v4 app without client-side URL routing (`activeTab` state in `App.jsx` switches between 7 views). All backend state flows downward from `App.jsx` props except per-tab secondary fetches (`DashboardScreen` history/trends, `RoutineScreen` route compare, `ChatScreen` messages, `CommunityScreen` reports, `LocationPicker` pincode/tree).
- **Backend Architecture:** Async FastAPI (`0.165.0`) ASGI service pooling outbound HTTP via a single `httpx.AsyncClient`, guarding external APIs with `CircuitBreakerRegistry`, caching responses across two tiers (in-memory `TTLCache` + optional `Redis`), persisting profiles/logs/IoT/community/observations via synchronous SQLAlchemy (`sqlite:///./data/urban_aq.db` in WAL mode), and running CPU/blocking tasks (`save_station_observations`, `genai.Client`) via `asyncio.to_thread`.
- **ML Architecture:** Strict separation between **Outdoor ML** (`XGBRegressor` delta models loaded from `ml_artifacts/pm25_forecaster.joblib` using identical `build_forecast_features` on CAMS/ERA5 series) and **Indoor Physics** (zero-ML deterministic single-zone mass-balance ODE in `indoor_advisor.py`).
- **Database Architecture:** **8 tables** in SQLite (`users`, `sessions`, `auth_rate_limits`, `household_profiles`, `action_logs`, `community_reports`, `iot_indoor_readings`, `historical_observations`) with `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, and additive `init_db()` migrations (`owner_user_id` FK, `author_user_id`, `auth_provider`, `google_sub`, `duration_minutes`).
- **Authentication & Authorization:** **Implemented (WP7 + Google Sign-In).** `Argon2id` password hashing (`argon2-cffi`), Google Identity Services ID token verification (`google.oauth2.id_token.verify_oauth2_token`), SHA-256 hashed opaque session tokens in `HttpOnly` cookies (`vayumitra_session`), session-bound `X-CSRF-Token` validation on all user mutations, per-user profile/impact ownership checks (`_require_profile_owner`), optional IoT device bearer-token auth (`ENABLE_IOT_INGESTION` / `IOT_DEVICE_TOKEN`), `TrustedHostMiddleware`, strict production `CORSMiddleware`, security response headers, and per-IP fixed-window + 15-minute auth abuse rate limits.

### 2.2 Architectural Mermaid Diagrams

#### Diagram 1: High-Level System Architecture
```mermaid
flowchart LR
    U["Browser User (React 19 + Vite SPA)"] -->|"HTTP /api/* (Vite Proxy or Nginx)"| API["FastAPI App (backend/app/main.py)"]
    API --> AGG["AQ Aggregator (aggregator.py)"]
    API --> RP["Routine & Plan Engine (routine_planner.py)"]
    API --> RAG["AI Assistant (assistant.py)"]
    API --> DB["SQLAlchemy + SQLite WAL (database.py)"]
    API --> LOC["Hierarchy Resolver (location_hierarchy.py)"]

    AGG -->|"3-Tier Ground + CAMS"| EXT["OpenAQ v3 · OGD CPCB · WAQI · Open-Meteo"]
    AGG -->|"Forecast"| MLP["XGBoost Delta Predictor (predictor.py)"]
    RP --> ODE["Indoor Mass-Balance ODE (indoor_advisor.py)"]
    RAG --> TFIDF["TF-IDF Retriever (retriever.py)"]
    RAG --> GEM["Google Gemini API (optional fallback)"]
    LOC --> PIN["India Post API & OSM Nominatim"]
```

#### Diagram 2: Frontend-to-Backend Communication
```mermaid
sequenceDiagram
    participant B as Browser (App.jsx)
    participant P as Vite Proxy (:5173) / Nginx (:80)
    participant M as FastAPI Middleware (:8000)
    participant H as Route Handlers (main.py)

    B->>P: Mount: GET /api/cities + GET /api/ml/metrics
    B->>B: navigator.geolocation.getCurrentPosition()
    alt GPS Granted
        B->>P: GET /api/air-quality/coords?lat&lon&name&hierarchy
    else GPS Denied / Unavailable
        B->>P: GET /api/air-quality/mumbai
    end
    B->>P: GET /api/profile/default_mumbai_family
    P->>M: Forward + X-Forwarded-For / X-Real-IP
    M->>H: Rate limit check -> Route execution -> Add X-Process-Time-Ms
    H-->>B: AirQualityOverview + HouseholdProfile JSON
    B->>P: POST /api/action-plan + GET /api/impact/{profile_id}
    B->>P: GET /api/air-quality/history + GET /api/air-quality/monthly-trends
```

#### Diagram 3: Backend Module Dependencies
```mermaid
flowchart TD
    MAIN["main.py"] --> AGG["data_providers/aggregator.py"]
    MAIN --> OM["data_providers/open_meteo_client.py"]
    MAIN --> LOC["location_hierarchy.py"]
    MAIN --> DB["db/database.py"]
    MAIN --> RP["engines/routine_planner.py"]
    MAIN --> RS["engines/route_scorer.py"]
    MAIN --> IMP["engines/impact.py"]
    MAIN --> AST["rag/assistant.py"]
    MAIN --> INDM["ml/indoor_model.py"]

    AGG --> OAQ["openaq_client.py"]
    AGG --> CPCB["cpcb_ogd_client.py"]
    AGG --> WAQI["waqi_client.py"]
    AGG --> OM
    AGG --> NAQI["engines/naqi.py"]
    AGG --> PRED["ml/predictor.py"]

    PRED --> FEAT["ml/features.py"]
    TRN["ml/train_forecaster.py"] --> FEAT
    RP --> IND["engines/indoor_advisor.py"]
    RP --> EXP["engines/exposure.py"]
    RP --> SUS["engines/sustainability.py"]
    AST --> RET["rag/retriever.py"]
```

#### Diagram 4: Data Ingestion and Processing Cascade (`_fetch_overview`)
```mermaid
flowchart TD
    REQ["_fetch_overview(lat, lon, ...)"] --> CCHK{"cache_get hit & !force_refresh?"}
    CCHK -->|Yes| RET["Return cached AirQualityOverview"]
    CCHK -->|No| GATH["asyncio.gather + CircuitBreakerRegistry"]
    GATH --> OM["fetch_open_meteo_context (CAMS + Weather)"]
    GATH --> CPCB["fetch_cpcb_ogd_stations"]
    GATH --> OAQ["fetch_openaq_nearby_stations (6h sensor gate + 24h mean)"]
    GATH --> WAQI["fetch_waqi_station + fetch_waqi_regional_bounds"]
    CPCB & OAQ & WAQI --> POOL["Pool & Sort by LIVE first, then distance_km"]
    POOL -->|"Candidate found"| T1["Tier 1: GROUND_STATION + compute_cpcb_naqi"]
    POOL -->|"No ground & CAMS ok"| T2["Tier 2: CAMS_MODEL + compute_cpcb_naqi"]
    POOL -->|"All failed/stale"| T3["Tier 3: UNAVAILABLE (never zero-imputed)"]
    T1 & T2 & T3 --> WHO["who_pm25_ratio = pm25 / 15.0 (WHO 24h)"]
    WHO --> LOG["save_station_observations() to SQLite"]
    LOG --> END["cache_set(600s) -> AirQualityOverview"]
```

#### Diagram 5: Outdoor Forecasting Pipeline (`v2.0.0`)
```mermaid
flowchart LR
    ARC["Open-Meteo CAMS (pm2_5) + ERA5 (temp, rh, wind, pressure, precip)"] --> RAW["outdoor_7cities_multiyear_hourly.csv (177,576 rows)"]
    RAW --> FE["Per-city build_forecast_features() (28 causal <=t features, dropna -> 177,240 rows)"]
    FE --> SPL["70/15/15 Chronological Split + 7-City LOCO CV"]
    SPL --> MOD["Compare Persistence, LinReg, RF, XGBoost x (Absolute vs Delta) for +1h/+6h/+24h"]
    MOD --> SAVE["Save pm25_forecaster.joblib (XGBoost delta) + forecaster_metrics.json (v1 preserved)"]
    LIVE["Live Past >=13h Open-Meteo CAMS + Weather"] --> FE2["Exact same build_forecast_features(include_targets=False)"]
    SAVE --> INF["predict_pm25_horizons()"]
    FE2 --> INF
    INF --> OUT["MLForecastSummary (+1h, +6h, +24h, provenance, base timestamp)"]
```

#### Diagram 6: Indoor Estimation Pipeline (Physics ODE)
```mermaid
flowchart TD
    INP["Inputs: outdoor_pm25 (optional), HouseholdProfile, optional IoT measured_indoor_pm25"] --> VAL["_validate_finite_non_negative() (reject NaN/Inf/<0)"]
    VAL --> PARAMS["Derive lambda, P from window_type & road; S/V from cooking+exhaust+incense; k_filter = CADR/V"]
    PARAMS --> INIT{"initial_indoor_pm25 or sensor given?"}
    INIT -->|Yes| C0S["C_in(0) = measured_val / override"]
    INIT -->|No| C0E["C_in(0) = P*lambda*C_out / (lambda + k_dep) (no S, no CADR)"]
    C0S & C0E --> ODE["_solve_analytical_ode(): if L==0 exact limit else -expm1(-L*t)"]
    ODE --> CF["Run counterfactual k_filter=0 -> filtration_benefit = C_no_purif - C_end"]
    ODE & CF --> OUT["Return separate measured_indoor_pm25_ug_m3 + predicted_indoor_pm25_ug_m3 + 3 unrounded terms + +/-30% illustrative range"]
```

#### Diagram 7: RAG Retrieval and Response Generation
```mermaid
flowchart TD
    Q["POST /api/chat (question, city_id, coords, profile)"] --> HC["SHA-256 cache_get('aq:chat:...') hit?"]
    HC -->|Yes| CACHED["Return cached ChatResponse"]
    HC -->|No| CTX["Resolve aq + generate_clean_air_action_plan(aq, profile, latest_iot)"]
    CTX --> RET["ScientificRetriever.search(question, top_k=3): TF-IDF +0.15 topic boost"]
    RET --> GEMCHK{"GEMINI_API_KEY configured?"}
    GEMCHK -->|Yes| GEM["asyncio.to_thread(genai.Client -> gemini-2.5-flash)"]
    GEM -->|Success| RES1["ChatResponse(used_gemini=True, citations)"]
    GEM -->|Exception / No Key| DET["_deterministic_grounded_reply() -> ChatResponse(used_gemini=False, citations)"]
    RES1 & DET --> CS["cache_set(180s) -> Return JSON"]
```

#### Diagram 8: User Request Lifecycle (`POST /api/action-plan`)
```mermaid
sequenceDiagram
    participant UI as IndoorScreen / App.jsx
    participant MW as main.py Middleware
    participant AP as build_action_plan()
    participant AQ as aggregator._fetch_overview()
    participant DB as database.get_latest_iot_pm25()
    participant RP as routine_planner.generate_clean_air_action_plan()

    UI->>MW: POST /api/action-plan {city_id, lat, lon, profile}
    MW->>MW: check_rate_limit(ip, "api", 120/min)
    MW->>AP: Dispatch validated ActionPlanRequest
    AP->>AQ: _resolve_aq() -> Ground/CAMS overview
    AP->>DB: Query latest IoTIndoorRow.pm25 for profile_id
    AP->>RP: generate_clean_air_action_plan(aq, profile, measured_indoor)
    RP->>RP: assess_indoor_air() -> _plan_for_member() x3 -> build_sustainable_catalog()
    RP-->>UI: CleanAirActionPlan (indoor_assessment + member_plans + actions)
```

---

## 3. Complete Application Flow

1. **Frontend Boot:** Browser loads `frontend/index.html` → `src/main.jsx` renders `<App />` (`StrictMode`). `App` fetches `/api/cities` and `/api/ml/metrics` while invoking browser geolocation (`6s` timeout). On success (`lat/lon` rounded to `4` decimals), `loadCityBundle()` requests `GET /api/air-quality/coords`; on denial/timeout, it defaults to `GET /api/air-quality/mumbai` plus `GET /api/profile/default_mumbai_family`.
2. **Backend Boot & Request Handling:** Uvicorn starts `app.main:app`, initializes SQLite WAL schema, seeds `default_mumbai_family`, loads `ScientificRetriever()` into memory, and warms all 7 city caches asynchronously. Incoming `/api/*` requests traverse `security_ratelimit_and_timing_middleware` (checking rate limits in `"chat"`, `"refresh"`, or `"api"` buckets) before Pydantic validates parameters/bodies.
3. **Live AQI Resolution & ML Execution:** `aggregator._fetch_overview` checks `cache_get`, runs 5 external coroutines concurrently (`Open-Meteo`, `CPCB OGD`, `OpenAQ v3`, `WAQI station`, `WAQI bounds`) wrapped in `CIRCUITS`, selects the nearest fresh (`LIVE` over `DELAYED`) ground station (or falls back to `CAMS_MODEL`, then `UNAVAILABLE`), runs `compute_cpcb_naqi` + `predict_pm25_horizons`, persists up to 25 station snapshots into SQLite `historical_observations`, and caches the response for `600s`.
4. **Personalized Plan Generation:** `App.jsx` passes `aq` city/coords + `profile` into `POST /api/action-plan`, which queries `get_latest_iot_pm25(profile_id)` and calls `generate_clean_air_action_plan()`, producing the `IndoorAssessment` (via `solve_mass_balance_scenario`), per-member exposure schedules, and budget-filtered action catalog.
5. **Errors & Unavailable Data:** Upstream failures trip `CIRCUITS` (`3` failures or `1` HTTP 429 -> `120s` cooldown) and fall through cleanly to Tier 2 CAMS or Tier 3 `Unavailable` without fabricating pollutants or zero-imputing `None`. Network/rate-limit errors surface an HTTP error string banner in `App.jsx`.

#### Sanitized Schema-Backed Request/Response Examples

**Example A: `POST /api/action-plan` Request**
```json
{
  "city_id": "vasind",
  "lat": 19.4065,
  "lon": 73.2675,
  "location_name": "Vasind",
  "profile": {
    "profile_id": "default_mumbai_family",
    "city_id": "vasind",
    "household_size": 4,
    "cooking_fuel": "lpg",
    "has_kitchen_exhaust": false,
    "burns_incense_or_coils": true,
    "has_air_purifier": false,
    "purifier_cadr_m3h": 0.0,
    "road_proximity": "main_road",
    "window_type": "openable",
    "budget_tier": "low",
    "members": []
  }
}
```

**Example B: `IndoorAssessment` Excerpt in `CleanAirActionPlan` Response (Observed `vasind` Shape)**
```json
{
  "estimated_indoor_pm25": 90.4,
  "measured_indoor_pm25_ug_m3": null,
  "predicted_indoor_pm25_ug_m3": 90.4,
  "indoor_risk_category": "High",
  "is_sensor_measured": false,
  "sensor_note": "1-hour physics scenario prediction (63.3-117.5 ug/m3 assumed illustrative range; not a physical sensor measurement).",
  "physics_breakdown": {
    "equation": "dC_in/dt = P * lambda * C_out + (S / V) - (lambda + k_dep + k_filter) * C_in",
    "units": "ug/m3 for all concentrations and contributions",
    "measured_indoor_pm25_ug_m3": null,
    "predicted_indoor_pm25_ug_m3": 90.4,
    "steady_state_pm25_ug_m3": 98.7,
    "initial_indoor_contribution_ug_m3": 14.9,
    "outdoor_infiltration_contribution_ug_m3": 48.5,
    "indoor_source_contribution_ug_m3": 27.1,
    "filtration_benefit_ug_m3": 0.0,
    "uncertainty_range_ug_m3": [63.3, 117.5],
    "confidence_indicator": "Assumed illustrative +/-30% scenario uncertainty range (not statistically validated)",
    "sensor_uncertainty_range_ug_m3": null,
    "sensor_uncertainty_note": "No indoor physical sensor linked.",
    "duration_hours": 1.0,
    "is_sensor_measured": false
  }
}
```

---

## 4. Frontend Audit

### 4.1 Component Hierarchy, Routing & State Management
- **Routing:** None (`window.location` / `react-router` are absent). `App.jsx` manages `activeTab` across 7 tabs (`dashboard`, `routine`, `indoor`, `sustainable`, `impact`, `chat`, `community`) plus the `pickerOpen` modal state for `LocationPicker.jsx`.
- **State:** React `useState` only (no Redux/Zustand/Context). Global app state in `App.jsx`: `cities`, `cityId` (`'mumbai'`), `liveCoords`, `locating`, `areaQuery`, `areaResults`, `pickerOpen`, `aq`, `mlMetrics`, `profile`, `plan`, `impact`, `loading`, `refreshing`, `error`.
- **Frontend Units & Formatting:** Concentrations shown in `µg/m³` (`CO` in `mg/m³`), distances in `km`, temperature in `°C`, wind in `km/h`, exposure in relative units (`µg-hr/m³`), CO₂e in `kg`.

### 4.2 Per-Screen Audit

| Screen (`Component`) | What the User Sees | Data Consumed & Endpoint(s) | Backend Provider Function(s) | Value Type & Frontend Math | Hardcoded / Simulated Aspects |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Air Quality** (`DashboardScreen.jsx`) | Advisory banner, full breadcrumb (`Country > State > District > Taluka > Area (Pincode) > Station`), NAQI hero (`0-500` scale bar), 24h avg & 1h/15m spot PM, WHO 24h multiplier (`pm25/15`), Weather glass card, compact map, 6 pollutant cards (`getPollutantStripe`), 24h/7d/30d history chart, 48h CAMS curve, v2 XGBoost (+1h/+6h/+24h), 2023–2026 YTD bar + Jan–Nov matched summary, regional map, clickable nearby station list, ML & Indoor Physics cards | `aq` (`/api/air-quality/{city}` or `/coords`), `mlMetrics` (`/api/ml/metrics`), `historyData` (`/api/air-quality/history`), `monthlyData` (`/api/air-quality/monthly-trends`) | `_fetch_overview`, `_load_ml_metrics`, `fetch_open_meteo_history`, `fetch_open_meteo_monthly_trends` | NAQI/pollutants: **Measured** (when Tier 1) or **Modeled** (Tier 2). History/Monthly/48h: **Modeled CAMS Reanalysis**. ML Forecast: **ML Predicted**. Frontend computes `scalePct = (naqi/500)*100` & weather haze label (`Smoky Haze`/`Humid Mist`/`Clear`) | `CITY_CENTERS` fallback coords for 7 cities; wind vector lines use fixed offsets `±0.09°` around `mapCenter` in `AirQualityMap.jsx` |
| **Indoor Advisor** (`IndoorScreen.jsx`) | Left form: cooking fuel, road proximity, budget tier, checkboxes (exhaust, incense, purifier), optional IoT PM2.5 input (`min="0", step="0.1"`). Right output: **Unambiguous split** — when sensor linked, shows `Measured Current Indoor Sensor` (`measured_indoor_pm25_ug_m3`) beside `Modeled 1h Scenario Forecast` (`predicted_indoor_pm25_ug_m3`); when unlinked, shows `Predicted Indoor Scenario Concentration (1h ODE)`. Below: Ventilation window, 3-term ODE contributions (`+Initial Carryover`, `+Outdoor Infiltration`, `+Indoor Sources S/V`), separate `Illustrative Range` (`70%–130%`), separate counterfactual block `Estimated purifier benefit vs. no-purifier scenario`, ODE formula, parameter provenance tags, assumptions/limitations, indoor hacks | `plan.indoor_assessment` (`/api/action-plan`), updates profile via `PUT /api/profile/{id}`, logs sensor via `POST /api/iot/indoor` | `assess_indoor_air` -> `solve_mass_balance_scenario`; `update_household_profile`; `ingest_iot_reading` | Live IoT: **Measured** (no tolerance claimed); Forecast + 3 terms + CADR counterfactual: **Deterministic ODE Modeled**; `V`, `k_dep`, `lambda`, `P`, `S`, default `C_in(0)`: **Assumed** | IoT UI only sends `{profile_id, pm25}` (no CO2/temp/RH/tolerance inputs rendered) |
| **Daily Routine & Routes** (`RoutineScreen.jsx`) | Per-member cards (`Kids`, `Commuting Parent`, `WFH Parent`) with exposure reduction `%`, recommendations, adjusted timeline slots; Route comparison form (`distance_km`, `mode`) + 3 scored route cards + corridor map | `plan.member_plans`, `/api/routes/compare` | `_plan_for_member`, `evaluate_routes` | Schedules & route scores: **Deterministic Modeled Estimates** | `RoutineScreen.jsx:193-225` draws hardcoded triangular lat/lon offsets (`base ± 0.025`, `±0.015`) instead of real road geometry! |
| **Sustainable Swaps** (`SustainableScreen.jsx`) | Tier filter (`all/free/low/medium/high`), 8 action cards separating `Exposure Impact` vs `Est. CO2e Savings`, `Log Completed Action` button | `plan.sustainable_catalog`, commits to `POST /api/impact/log` | `build_sustainable_catalog`, `log_impact_action` | **Estimated / Catalog Assumptions** | `handleCommit` (`lines 21-27`) **hardcodes** `trips_or_occurrences: 1, distance_km: 10, replaced_mode: 'petrol_car', chosen_mode: 'metro'` regardless of which action was clicked! |
| **Impact Tracker** (`ImpactScreen.jsx`) | 4 KPI cards (`Actions Completed`, `Est. Exposure Change`, `High-Pollution Time Mitigated`, `Est. CO2e Avoided`) blank (`--`) until logged + breakdown list + `Reset Logs` | `impact` (`GET /api/impact/{id}`, `DELETE /api/impact/{id}`) | `compute_impact_summary` | **Deterministic Emission/Time Accounting** from logged entries (`has_sufficient_data` flag) | Always passes `cityId` without `liveCoords` to `/api/impact/{id}` |
| **AI Assistant** (`ChatScreen.jsx`) | Sample prompt chips, single-turn Q&A feed with `Gemini + ML Grounded` or `ML + Rule Engine Mode` badge, 3 citation cards, disclaimer | `/api/chat` | `answer_clean_air_question`, `get_retriever` | Text: **LLM Generated (Gemini)** or **Deterministic Template** grounded on API metrics | Single-turn only (no prior message history sent); header text still mentions `"Indoor ML models"` (`line 53`) |
| **Community** (`CommunityScreen.jsx`) | Local hotspot form (`neighborhood`, `observation_type`, `severity`, `note`), verified reference banner, crowdsourced feed + joint Leaflet map | `GET/POST /api/community`, `aq` | `get_community_reports`, `post_community_report` | Crowdsourced text vs verified station data | Community pins scattered via index-based coordinate jitter (`lines 193-194`) because backend DB stores no lat/lon! |
| **Location Picker** (`LocationPicker.jsx`) | Modal with 6-digit Indian Pincode quick auto-fill + 6-level cascading selects (`Country -> State -> District -> Taluka -> Area -> Pincode`) | `/api/locations/hierarchy`, `/pincode/{pin}`, `/resolve` | `INDIA_HIERARCHY`, `lookup_india_pincode`, `geocode_hierarchical_location` | Country/Postal metadata from **India Post API** & **OSM Nominatim** | `INDIA_HIERARCHY` has curated subset (Maharashtra/Delhi/Karnataka); any other area requires pincode lookup |

---

## 5. Backend and API Audit

### 5.1 Complete Endpoint Reference (`backend/app/main.py` — 28 HTTP Routes)
*(Every `/api/*` route except `/api/health` is subject to per-IP rate limiting via `check_rate_limit`. Authentication + `X-CSRF-Token` + resource ownership are enforced on all user mutations (`PUT /api/profile/*`, `POST /api/impact/log`, `DELETE /api/impact/*`, `POST /api/community`, `POST /api/auth/logout`) and private reads (`GET /api/profile/*`, `GET /api/impact/*`). `POST /api/iot/indoor` requires explicit `ENABLE_IOT_INGESTION=true` and `X-IoT-Token` / `Authorization: Bearer` matching `IOT_DEVICE_TOKEN` or user session ownership.)*

| Method & Route | Handler (`main.py`) | Auth & CSRF | Request Schema / Query | Response Schema / Structure |
| :--- | :--- | :--- | :--- | :--- |
| `POST /api/auth/register` | `register_account` | Public (15m rate limit) | `AuthRegisterRequest` | `AuthSessionResponse` + `Set-Cookie` (`HttpOnly`) |
| `POST /api/auth/login` | `login_account` | Public (15m rate limit) | `AuthLoginRequest` | `AuthSessionResponse` + `Set-Cookie` (`HttpOnly`) |
| `GET /api/auth/google/config` | `get_google_auth_config` | Public | None | `GoogleAuthConfigResponse` (`enabled`, `client_id`) |
| `POST /api/auth/google` | `google_sign_in` | Public (15m rate limit) | `GoogleAuthRequest` (`credential` ID token) | `AuthSessionResponse` + `Set-Cookie` (`HttpOnly`) |
| `POST /api/auth/logout` | `logout_account` | Cookie + `X-CSRF-Token` | None | `{"status": "logged_out", ...}` (revokes session) |
| `GET /api/auth/me` | `get_current_session` | Session cookie | None | `AuthSessionResponse` (`user`, `profile`, `csrf_token`) |

| Method & Route | Handler (`main.py`) | Request Schema / Query | Response Schema / Structure | Internal Functions & I/O | Error Handling |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET /api/health` | `health` (`L181`) | None | `Dict` (`status`, `cache_backend`, key booleans, `provider_circuits`, `live_observations_logged`, `cities`) | `cache_status()`, `CIRCUITS.snapshot()`, `count_historical_observations()` | Implicit 500 |
| `GET /api/ml/metrics` | `get_ml_metrics` (`L198`) | None | `{"outdoor_forecaster": JSON\|None, "indoor_estimator": Dict}` | `_load_ml_metrics()`, reads `forecaster_metrics.json`, `get_indoor_estimator_metadata()` | Returns `None` if file missing |
| `GET /api/cities` | `list_cities` (`L203`) | None | `List[Dict]` (7 preset city configs) | Iterates `CITIES.values()` | Static in-memory |
| `GET /api/locations/hierarchy` | `get_location_hierarchy` (`L290`) | None | `Dict` (`INDIA_HIERARCHY`) | Static dict | Static |
| `GET /api/locations/pincode/{pincode}` | `get_location_by_pincode` (`L296`) | Path `pincode: str` | `Dict` (`found`, hierarchy, `lat/lon`, `areas`) | `lookup_india_pincode()` (cache `24h` + `api.postalpincode.in` + Nominatim) | `400` if non-6-digit; upstream errors 500 |
| `GET /api/locations/resolve` | `resolve_hierarchical_location` (`L303`) | Query strings + optional `lat/lon` | `Dict` (`country..pincode`, `lat`, `lon`) | `geocode_hierarchical_location()` if coords absent | `404` if Nominatim fails |
| `GET /api/geocode` | `geocode_area` (`L331`) | Query `q` (`min_length=2`) | `List[{display_name, name, lat, lon}]` | HTTP GET OSM Nominatim (`limit=5`) | Swallows exceptions -> `[]` |
| `GET /api/air-quality/coords` | `get_air_quality_coords` (`L359`) | `lat [-90..90]`, `lon [-180..180]`, hierarchy params, `refresh` | `AirQualityOverview` | `_resolve_aq()` -> `_reverse_geocode_details()` -> `get_air_quality_by_coords()` | Provider failures guarded -> fallback |
| `GET /api/air-quality/history` | `get_air_quality_history` (`L387`) | `city_id`, optional `lat/lon`, `days [1..30]`, `compare_city_id` | `Dict` (`days`, `source`, `points`, `min_point`, `max_point`, `compare_city_name`) | `fetch_open_meteo_history()` (cached `1800s`) | Raises HTTPStatusError (500) |
| `GET /api/air-quality/monthly-trends` | `get_air_quality_monthly_trends` (`L418`) | `city_id`, optional `lat/lon` | `Dict` (`source`, `comparison_window`, `monthly_bars`, `annual_summary`, `most/least_polluted`) | `fetch_open_meteo_monthly_trends()` (cached `21600s`) | Raises HTTPStatusError (500) |
| `GET /api/air-quality/{city_id}` | `get_air_quality` (`L430`) | Path `city_id`, `refresh: bool` | `AirQualityOverview` | `get_city_air_quality()` | `404` if not in `CITIES` |
| `GET /api/profile/{profile_id}` | `get_household_profile` (`L437`) | Path `profile_id` | `HouseholdProfile` | `load_profile()`, seeds `default_mumbai_family()` if absent | DB error -> 500 |
| `PUT /api/profile/{profile_id}` | `update_household_profile` (`L447`) | Path `profile_id`, Body `HouseholdProfile` | `HouseholdProfile` | `save_profile()` | DB error -> 500 |
| `POST /api/action-plan` | `build_action_plan` (`L454`) | `ActionPlanRequest` | `CleanAirActionPlan` | `_resolve_aq()`, `get_latest_iot_pm25()`, `generate_clean_air_action_plan()` | Validation 422 / upstream fallback |
| `POST /api/routes/compare` | `compare_routes` (`L463`) | `RouteOptionRequest` | `List[RouteComparison]` | `_resolve_aq()`, `evaluate_routes()` | Validation 422 |
| `GET /api/impact/{profile_id}` | `get_impact` (`L470`) | Path `profile_id`, Query `city_id` | `ImpactSummary` | `list_action_logs()`, if non-empty recomputes plan for `city_id` + `compute_impact_summary()` | Note: ignores custom `coords`! |
| `POST /api/impact/log` | `log_impact_action` (`L483`) | Body `ActionLogInput`, Query `city_id` | `ImpactSummary` | `add_action_log()` -> `get_impact()` | Validation 422 |
| `DELETE /api/impact/{profile_id}` | `reset_impact_logs` (`L489`) | Path `profile_id` | `ImpactSummary` (blank) | `clear_action_logs()` -> `compute_impact_summary([])` | DB error -> 500 |
| `POST /api/chat` | `chat_assistant` (`L495`) | `ChatRequest` | `ChatResponse` | `_resolve_aq()`, `get_latest_iot_pm25()`, `generate_clean_air_action_plan()`, `answer_clean_air_question()` | Fallback to deterministic reply on Gemini fail |
| `GET /api/community/{city_id}` | `get_community_reports` (`L504`) | Path `city_id` | `Dict` (`city_id`, `reports`, `disclosure`) | `list_community_reports()` (limit 25 desc) | DB error -> 500 |
| `POST /api/community` | `post_community_report` (`L514`) | `CommunityReportInput` | Created report dict + badge | `add_community_report()` | Validation 422 |
| `POST /api/iot/indoor` | `ingest_iot_reading` (`L519`) | `IoTReadingInput` | `{"status": "recorded", "note": ...}` | `save_iot_reading()` | No auth; no `ge=0` / finite Pydantic check on `pm25`! |

### 5.2 Deep Trace of IoT Ingestion Flow (`POST /api/iot/indoor`)
1. **Ingress (`main.py:173-179, 519-528`):** Receives `IoTReadingInput` (`profile_id: str`, `pm25: float`, optional `co2_ppm`, `temperature_c`, `humidity_pct`). Note: `iot_device_token` / `enable_iot_ingestion` from `config.py` are **not** checked, and `pm25` lacks `ge=0.0` / `allow_inf_nan=False` at the Pydantic boundary (negative or `NaN` float could reach SQLite!).
2. **Persistence (`database.py:50-58, 220-234`):** Inserts into `iot_indoor_readings` (`id`, `profile_id`, `pm25`, `co2_ppm`, `temperature_c`, `humidity_pct`, `created_at`). **No sensor model ID, calibration date, or tolerance percentage column exists in the table or schema.**
3. **Retrieval & Consumption:** On `POST /api/action-plan` (`L459`) or `POST /api/chat` (`L499`), `get_latest_iot_pm25(profile.profile_id)` returns only the scalar float `row.pm25` (most recent `id`). This passes into `assess_indoor_air(..., measured_indoor_pm25=...)` → `solve_mass_balance_scenario(...)`. Because `sensor_tolerance_pct` defaults to `None` everywhere in the API path, **sensor calibration/tolerance metadata is explicitly unavailable** (`sensor_uncertainty_range_ug_m3: null`, `"Sensor tolerance unavailable (not provided by IoT ingestion; no universal tolerance assumed)."`).

---

## 6. Outdoor Air Quality and Forecasting Pipeline

### 6.1 Data Provenance Clarification (Critical)
- **Live Ground Stations (`Tier 1`, `source_tier="ground_station"`):** Come from **CPCB / OGD India** (`api.data.gov.in`), **OpenAQ v3** (`api.openaq.org/v3`, often relaying MPCB/CPCB continuous analyzers with 6h per-sensor staleness gate, `ppb`->`ug/m3` unit conversion, and `/v3/sensors/{id}/hours` 24h rolling mean for PM2.5/PM10 while keeping `spot_pm25`/`spot_pm10`), and **WAQI / AQICN**.
- **Modeled / Reanalysis Data (`Tier 2`, History, Monthly Trends & ML Training):** Come from **Open-Meteo CAMS** (`air-quality-api.open-meteo.com/v1/air-quality`) and **ERA5 Reanalysis** (`archive-api.open-meteo.com/v1/archive` for training; `/v1/forecast` for weather snapshot + 48h CAMS trajectory). These are gridded atmospheric model fields (`0.1°–0.4°`), **not** physical CPCB ground-station telemetry, and are explicitly labeled as such in UI cards, `forecaster_metrics.json`, and `MLForecastSummary.data_provenance`.

### 6.2 Multi-Year ML Training Pipeline (`backend/app/ml/train_forecaster.py`, `v2.0.0`)
- **Dataset (`data/processed/outdoor_7cities_multiyear_hourly.csv`):**
  - Grid points: `7` coordinates matching `CITIES` (`delhi`, `mumbai`, `pune`, `bengaluru`, `nashik`, `thane`, `vasind`), `0` physical CPCB station IDs.
  - Date range: Raw `2024-01-01 00:00` to `2026-11-22 23:00` IST (`177,576` raw hourly rows; **2026 is YTD Jan–Nov 22, not a complete 12-month year**). Usable after 24h boundary lags & targets: `2024-01-02 00:00` to `2026-11-21 23:00` (**`177,240` rows**, `25,320` per city, `336` boundary NaN rows dropped cleanly per city).
  - Raw missingness: `0.0%` missing (`0` NaNs across all raw CSV columns).
  - Seasons (`177,240` usable): Monsoon Jun–Sep (`61,488`), Summer Mar–May (`46,368`), Winter Dec–Feb (`40,152`), Post-Monsoon Oct–Nov (`29,232`).
- **Targets Evaluated Independently (`h ∈ {1, 6, 24}`):**
  - Absolute: `target_pm25_{h}h = pm25.shift(-h)`
  - Delta: `target_delta_{h}h = pm25.shift(-h) - pm25` (predicted delta added back to `pm25` at forecast issuance `t`, clamped `>= 0.0`).
- **Feature Table (`backend/app/ml/features.py:build_forecast_features`, 28 features total):**

| Feature Name | Formula / Calculation | Source Columns | Time Window | Causal at `t`? | Leakage Risk |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `hour_sin`, `hour_cos` | `sin/cos(2*pi*hour/24)` | `timestamp` | `t` | Yes | None |
| `month_sin`, `month_cos` | `sin/cos(2*pi*(month-1)/12)` | `timestamp` | `t` | Yes | None |
| `day_of_week` | `timestamp.dt.dayofweek` | `timestamp` | `t` | Yes | None |
| `is_winter` | `month in [11,12,1,2]` | `timestamp` | `t` | Yes | None |
| `is_monsoon` | `month in [6,7,8,9]` | `timestamp` | `t` | Yes | None |
| `pm25` | Current CAMS PM2.5 | `pm25` | `t` | Yes | None |
| `pm25_lag_1h`, `_3h`, `_6h`, `_24h` | `pm25.shift(k)` (`k=1,3,6,24`) | `pm25` | `[t-k]` per city | Yes | None |
| `pm25_delta_1h`, `_3h`, `_24h` | `pm25 - pm25.shift(k)` | `pm25` | `[t-k, t]` per city | Yes | None |
| `pm25_roll_mean_6h`, `_24h` | Causal rolling mean (`min_periods=3/12`) | `pm25` | `[t-5..t]`, `[t-23..t]` | Yes | None |
| `pm25_roll_std_6h` | Causal rolling std (`min_periods=3`) | `pm25` | `[t-5..t]` | Yes | None |
| `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `surface_pressure`, `precipitation` | Observed ERA5 reanalysis / Open-Meteo weather at issuance | Weather cols | `t` | Yes *(no future forecast used)* | Uses ERA5 reanalysis at `t` rather than operational NWP weather forecast uncertainty |
| `temp_delta_3h`, `rh_delta_3h`, `wind_delta_3h`, `pressure_delta_6h` | `x(t) - x(t-k)` | Weather cols | `[t-k, t]` | Yes | None |
| `stagnation_index` | `relative_humidity_2m / max(wind_speed_10m, 1.0)` | `rh`, `wind` | `t` | Yes | None |

*(Note: Training and offline test evaluate strictly causal weather observations up to `t` — **not** future weather forecasts or observed future weather `t+h`.)*

### 6.3 Evaluation Results (`ml_artifacts/forecaster_metrics.json`, Verbatim Stored Numbers)
- **Validation Splits:**
  - Chronological `70 / 15 / 15`: Train `124,067` (`2024-01-02..2026-01-09`), Val `26,587` (`2026-01-09..2026-06-16`), Test `26,586` (`2026-06-16..2026-11-21`, Monsoon + Post-Monsoon only).
  - Leave-One-City-Out (`LOCO`): Trains on 6 cities, tests on 1 completely held-out city across all 4 seasons (`25,320` rows/city).

**Chronological Test Metrics (`n = 26,586`):**

| Horizon | Winner & Mode | Persistence MAE / RMSE / R² | LinReg (delta) MAE / RMSE / R² | RF (delta) MAE / RMSE / R² | **XGBoost (delta) MAE / RMSE / R² (Band)** | Val MAE (`delta` vs `abs` XGB) | v1 Benchmark (`180d Ridge`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **+1h** | `XGBoost` `delta` | `2.26 / 4.60 / 0.978` | `1.91 / 4.00 / 0.984` | `1.60 / 3.58 / 0.987` | **`1.58 / 3.52 / 0.987` (`96.2%`)** | `1.95` vs `2.11` | `3.01 / 5.34 / 0.975` |
| **+6h** | `XGBoost` `delta` | `8.60 / 15.68 / 0.750` | `7.19 / 12.46 / 0.842` | `6.63 / 11.60 / 0.863` | **`6.14 / 11.12 / 0.874` (`85.0%`)** | `8.23` vs `8.25` | `11.81 / 17.87 / 0.726` |
| **+24h** | `XGBoost` `delta` | `8.50 / 15.92 / 0.745` | `8.49 / 15.07 / 0.771` | `8.00 / 14.55 / 0.786` | **`7.89 / 14.30 / 0.794` (`80.8%`)** | `10.56` vs `10.62` | `13.56 / 20.70 / 0.639` |

**7-City Leave-One-City-Out (`LOCO`) Summary (`XGBoost delta`):**
- **`+1h` Mean LOCO:** MAE **`1.83`** vs Persistence `2.52` (`RMSE 3.29`, `R² 0.980`, `beats_persistence: true` on all 7 cities individually — Delhi `4.61` vs `6.05`, Mumbai `1.39` vs `2.03`, Pune `1.44` vs `2.16`, Bengaluru `1.42` vs `1.98`, Nashik `1.22` vs `1.62`, Thane `1.41` vs `2.03`, Vasind `1.29` vs `1.74`).
- **`+6h` Mean LOCO:** MAE **`7.81`** vs Persistence `9.89` (`RMSE 11.68`, `R² 0.758`, `beats_persistence: true` on all 7 cities — Delhi `20.88` vs `24.72`, Mumbai `5.61` vs `7.43`, Pune `5.84` vs `8.96`, Bengaluru `5.15` vs `7.34`, Nashik `4.95` vs `6.41`, Thane `5.76` vs `7.43`, Vasind `6.47` vs `6.91`).
- **`+24h` Mean LOCO:** MAE **`9.60`** vs Persistence **`9.55`** (`RMSE 14.10`, `R² 0.650`, **`beats_persistence: false`**). Beats persistence on Mumbai (`7.51 vs 8.33`), Pune (`6.89 vs 7.33`), Bengaluru (`6.26 vs 6.60`), Nashik (`6.44 vs 6.77`), Thane (`7.49 vs 8.33`); ties Vasind (`7.27 vs 7.26`); **fails specifically when extreme Delhi winter smog is held out (`25.31 vs 22.25`, `R² 0.324`)**.
- **Serialization & Runtime Loading:** Saved in `ml_artifacts/pm25_forecaster.joblib` (`2.18 MB`, `v2.0.0`, v1 preserved in `pm25_forecaster_v1_backup.joblib`). `predictor.py:predict_pm25_horizons` lazy-loads `_OUTDOOR_BUNDLE`, builds a DataFrame strictly from `past_points` (Open-Meteo CAMS/ERA5 timeline `<= now_str`, minimum 13 points), executes `build_forecast_features(..., include_targets=False)`, predicts delta added to `base_cams_pm` (never mixing ground station PM2.5 into CAMS lags), or falls back to `anchored_cams_meteorology_baseline` on exception.

---

## 7. Indoor Air Quality Estimator — Deep Mathematical and Code Audit

### 7.1 Governing Mass-Balance ODE & Dimensional Analysis (`backend/app/engines/indoor_advisor.py`)
$$\frac{dC_{\text{in}}}{dt} = P \lambda C_{\text{out}} + \frac{S}{V} - (\lambda + k_{\text{dep}} + k_{\text{filter}}) C_{\text{in}}$$

| Symbol / Code Variable | Meaning & Unit | Source / Provenance | Default Value / Mapping |
| :--- | :--- | :--- | :--- |
| $C_{\text{in}}$ (`measured` / `predicted`) | Indoor PM2.5 ($\mu\text{g/m}^3$) | Measured (`iot_indoor_readings`), override, or ODE solved | Derived (`>= 0.0`) |
| $C_{\text{out}}$ (`c_out`) | Outdoor PM2.5 ($\mu\text{g/m}^3$) | Ground station / CAMS API, or assumed `65.0` if `None` | Assumed `65.0` when `None` |
| $P$ (`penetration`) | Particle penetration factor (`[0, 1]`, dimensionless) | Derived from `window_type` + `road_proximity` | `sealed_ac=0.62`, `limited=0.74`, `openable=0.84` (`±0.04/+0.05` road) |
| $\lambda$ (`ach`) | Air exchange rate ($\text{h}^{-1}$) | Derived from `window_type`, `c_out`, `road_proximity` | `sealed_ac=0.35`, `limited=0.65`, `openable=(1.45 if C_out<90 else 0.90)` (`-0.05/+0.15` road) |
| $S$ (`s_total_ug_h`) | Indoor particle emission rate ($\mu\text{g/h}$) | Cooking fuel × exhaust efficiency + incense + baseline | `electric_induction=450`, `lpg=2600`, `mixed=4200`, `biomass=11000` (`*0.42` if exhaust); `incense=3200`; `baseline=350` |
| $V$ (`v_m3`) | Room volume ($\text{m}^3$) | Assumed constant (`> 0`) | `DEFAULT_ROOM_VOLUME_M3 = 120.0` ($\sim 40\,\text{m}^2 \times 3\,\text{m}$) |
| $k_{\text{dep}}$ (`k_dep`) | Natural deposition rate ($\text{h}^{-1}$) | Assumed constant | `NATURAL_DEPOSITION_RATE_H = 0.40` |
| $\text{CADR}$ (`rated_cadr`) | Purifier rated Clean Air Delivery Rate ($\text{m}^3/\text{h}$) | User `purifier_cadr_m3h` or assumed `250.0` if `has_air_purifier` | Already incorporates single-pass filter efficiency |
| $k_{\text{filter}}$ (`k_filter`) | Purifier loss rate ($\text{h}^{-1}$) | Exact formula `rated_cadr / v_m3` | **No extra filter-efficiency multiplier** (avoids double-counting) |

**Dimensional Check:** Fluxes $P\lambda C_{\text{out}} \in \mu\text{g}/(\text{m}^3\cdot\text{h})$ and $S/V \in \mu\text{g}/(\text{m}^3\cdot\text{h})$ match loss rate $(\lambda + k_{\text{dep}} + k_{\text{filter}})C_{\text{in}} \in \mu\text{g}/(\text{m}^3\cdot\text{h})$; $L \cdot t$ is dimensionless.

### 7.2 Analytical Solution, Zero-Loss Edge, Stability & Validation (`_solve_analytical_ode`, `L103-140`)
- Let $L = \lambda + k_{\text{dep}} + k_{\text{filter}}$ (`total_loss`).
- **Exact Zero-Loss Branch (`if total_loss == 0.0:`):** Computes conservative limit $C_{\text{in}}(t) = C_{\text{in}}(0) + (P\lambda C_{\text{out}}) t + (S/V)t$; steady-state returns `c_end` if sources/infiltration are zero, else `inf` (mapped to `None` in JSON).
- **Every Positive Loss (`total_loss > 0.0`, including `< 1e-12`):** Uses `decay = math.exp(-lt)` and `one_minus_decay = -math.expm1(-lt)` (avoids catastrophic cancellation for tiny $Lt$):
  $$C_{\text{init\_term}} = C_{\text{in}}(0)e^{-Lt}, \quad C_{\text{out\_term}} = \frac{P\lambda C_{\text{out}}}{L}\bigl(-\text{expm1}(-Lt)\bigr), \quad C_{\text{src\_term}} = \frac{S/V}{L}\bigl(-\text{expm1}(-Lt)\bigr)$$
  $$C_{\text{end}} = C_{\text{init\_term}} + C_{\text{out\_term}} + C_{\text{src\_term}}$$
- **Validation (`_validate_finite_non_negative`, `L42-53`):** Rejects `NaN`, `inf`, `-inf`, and negative inputs (`duration_hours < 0`, `outdoor_pm25 < 0`, `measured_indoor_pm25 < 0`, `sensor_tolerance_pct < 0`, `room_volume_m3 <= 0`, `penetration_factor > 1.0`, etc.) with `ValueError`. Zero PM2.5 readings (`0.0`) are accepted.
- **Default Initial Condition (`L221-224`):** When neither `initial_indoor_pm25` nor `measured_indoor_pm25` is provided, $C_{\text{in}}(0) = \frac{P\lambda C_{\text{out}}}{\lambda + k_{\text{dep}}}$ (`0.0` if $\lambda + k_{\text{dep}} == 0.0$), explicitly labeled `"assumed_outdoor_background_equilibrium (infiltration + deposition only; excludes indoor sources & purifier)"`.

### 7.3 Outputs, Counterfactuals, Tolerance & Legacy Field Consumer Audit
- **Measured vs. Predicted vs. Counterfactual vs. Illustrative Uncertainty:**
  - `measured_indoor_pm25_ug_m3`: Current sensor value (`None` when unlinked). Never overwritten by forecast or relabeled as predicted.
  - `predicted_indoor_pm25_ug_m3`: Authoritative modeled ODE concentration after `duration_hours` (`1.0 h` in `assess_indoor_air`). Unrounded 3 terms sum identically (`< 1e-9`) to `unrounded_conservation_ug_m3["predicted_indoor_pm25"]`.
  - `filtration_benefit_ug_m3`: Evaluated separately via counterfactual difference $C_{\text{no\_purifier}}(t) - C_{\text{with\_purifier}}(t)$ (`L236-246`). Not subtracted from the 3-term breakdown.
  - `uncertainty_range_ug_m3`: `[0.70 * predicted, 1.30 * predicted]`, explicitly disclosed as an **assumed illustrative $\pm 30\%$ range (not statistically validated)**.
  - `sensor_uncertainty_range_ug_m3`: Unsupported through `POST /api/iot/indoor` & `assess_indoor_air()` (`None`, explicit note `"Sensor tolerance unavailable..."`). Only computed if `sensor_tolerance_pct` is passed directly to `solve_mass_balance_scenario`.
- **Consumer Audit (`estimated_indoor_pm25`, `predicted_indoor_pm25_ug_m3`, `measured_indoor_pm25_ug_m3`, `physics_breakdown`):**
  - `schemas.py:170`: `IndoorAssessment.estimated_indoor_pm25` is documented explicitly as the legacy headline field (`measured` when IoT sensor is linked, else `predicted`).
  - `routine_planner.py:244`: Passes `indoor.estimated_indoor_pm25` as baseline indoor PM2.5 to `_plan_for_member()`.
  - `eval/ab_benchmark.py:81`: Prints `plan.indoor_assessment.estimated_indoor_pm25`.
  - `frontend/src/components/IndoorScreen.jsx:125-175`: Displays **Measured Current Indoor Sensor** (`measured_indoor_pm25_ug_m3`) and **Modeled 1h Scenario Forecast** (`predicted_indoor_pm25_ug_m3`) separately when `is_sensor_measured` is true, and `predicted_indoor_pm25_ug_m3` when unmeasured.
  - `backend/app/rag/assistant.py:61, 161`: References `indoor.estimated_indoor_pm25` and `indoor.sensor_note` cleanly in prompt & deterministic fallback.

---

## 8. RAG and LLM Architecture (`backend/app/rag/`)

- **Knowledge Source:** Static JSON file [scientific_corpus.json](backend/app/rag/knowledge_base/scientific_corpus.json) containing **10 pre-chunked documents** (WHO 2024 personal interventions & EURO actions, CPCB NAQI 2014, Thakur & Patel 2023, DALTON IIT-KGP 2024, DIY filtration 2023, Multimodal routing 2022, CEEW 2022, IPCC/ARAI/CEA 2023, Neuro-Air 2026). **Zero dynamic PDF/web ingestion or splitting pipeline exists.**
- **Retrieval (`retriever.py:ScientificRetriever`):**
  - Fits `sklearn.feature_extraction.text.TfidfVectorizer(stop_words="english", ngram_range=(1, 2))` on `{title} {topic} {source} {content}` once via singleton `get_retriever()`.
  - `search(query, top_k=3)` scores `cosine_similarity` plus deterministic `+0.15` boosts on exact domain keyword sets (`window/cook/lpg/incense/purifier` -> `indoor` topic; `run/jog/kids/mask/n95` -> `health_exposure` / `masks_exercise_indoor`; `route/commute/metro` -> `routing_commute` / `emissions_impact`).
  - **Absent Components Confirmed Not Implemented:** No embedding model, no vector DB (no FAISS or ChromaDB despite `.gitignore` entries `chroma_db/` / `faiss_index/`), no BM25 library (`rank_bm25`), no Reciprocal Rank Fusion (RRF), no cross-encoder reranker, and no multi-turn conversation history (`ChatRequest` only carries a single `question`).
- **Response Synthesis (`assistant.py:answer_clean_air_question`):**
  - Computes SHA-256 cache key over `{city_id}|{naqi}|{budget_tier}|{has_air_purifier}|{question}` (`180s` TTL).
  - Assembles live metrics (`station`, `naqi`, `pollutants`, `weather`, `ml_forecast`, `indoor_assessment`, `member_plans`) and top-3 retrieved docs into a structured Gemini prompt (`settings.gemini_model`, default `gemini-2.5-flash`) via `google.genai.Client` inside `asyncio.to_thread()`.
  - On missing API key or Gemini exception, executes `_deterministic_grounded_reply()` using regex/keyword branching and live numbers + inline bracketed citations.
  - **Hallucination Risk:** Gemini prompt instructs `"NEVER invent or alter numbers"`, and `citations` array always comes deterministically from `ScientificRetriever`, **however** there is **no post-generation numeric verifier** checking Gemini's free-text `answer` against the input payload. Cache key also omits `liveCoords` lat/lon (`line 101`), which can return cached city-level answers across distinct neighborhoods within the same `city_id` for `180s`.

---

## 9. Other Modules and Features

| Feature | Classification | Source File(s) & Implementation Notes |
| :--- | :--- | :--- |
| **Personalized Daily Action Plan** | **Fully Implemented** (Heuristic/Deterministic) | `engines/routine_planner.py:generate_clean_air_action_plan` integrates `indoor_advisor`, `_plan_for_member`, and `sustainability` catalog sorted by `profile.budget_tier`. |
| **Routine Planner & Exposure Estimation** | **Fully Implemented** (Model-Based) | `engines/routine_planner.py:_plan_for_member` & `engines/exposure.py:compute_slot_exposure` compute `C * mult * hrs * f_act * (1 - eta)`. Note: `improved_indoor` assumes fixed `0.80 * indoor_pm25` (`routine_planner.py:195`) rather than re-solving the indoor ODE. |
| **Pollution-Aware Routing** | **Prototype / Synthetic** | `engines/route_scorer.py:evaluate_routes` evaluates 3 hardcoded profiles (`1.28x` highway, `0.86x` secondary, `0.62x` metro) without real road-network APIs; `RoutineScreen.jsx:193-225` draws hardcoded triangular lat/lon polylines. |
| **Sustainable Alternatives Catalog** | **Fully Implemented** (Frontend Commit Hardcoded) | `engines/sustainability.py` builds 8 budget-tiered actions. However, `SustainableScreen.jsx:21-27` hardcodes `petrol_car -> metro, 10 km` for **every** committed card. |
| **Impact Tracker Dashboard** | **Fully Implemented** (Deterministic Accounting) | `engines/impact.py:compute_impact_summary` starts blank (`has_sufficient_data=False`, `--`), aggregates ARAI/CEA/IPCC `CO2e` factors separately from exposure `%`. `certified_hepa_monitor` has no calculation branch in `impact.py`. |
| **Community Action Intelligence** | **Partially Implemented** | `main.py` `/api/community` + `CommunityScreen.jsx` persist crowdsourced neighbourhood reports in SQLite and separate them from verified CPCB stations. Missing: geo-coordinates in DB (UI jitters pins), upvote/verification workflow, community challenges. |
| **Health & Inversion Advisories** | **Fully Implemented** | `aggregator.py:_build_alerts` & `open_meteo_client.py:assess_inversion_risk` trigger rule-based alerts from NAQI bands, PM2.5, and nocturnal wind/RH/Temp thresholds. Not personalized to clinical medical records. |
| **User Profiles & Preferences** | **Fully Implemented** (Multi-User Auth + Google Sign-In) | `users` (`Argon2id` + Google `google_sub`), `sessions` (`SHA-256` + CSRF), and `household_profiles` (`owner_user_id` FK) enforce per-user ownership and isolate legacy unowned records. |
| **IoT Sensor Integration** | **Implemented** (Gated HTTP + Bounds; No MQTT) | `POST /api/iot/indoor` validates `pm25 >= 0` finite floats, enforces `ENABLE_IOT_INGESTION` + `IOT_DEVICE_TOKEN` (or authenticated owner), and stores in `iot_indoor_readings`. `MQTT_BROKER_URL` remains an unused stub. |
| **Push / Email Notifications** | **Not Found** | Zero email/SMS/push/webhook schedulers exist. |

---

## 10. Database and Data Models (`backend/app/db/database.py`)

- **Engine & Concurrency:** Synchronous SQLAlchemy `create_engine` defaulting to `sqlite:///./data/urban_aq.db` (supports PostgreSQL URL via `DATABASE_URL`). SQLite runs `check_same_thread=False` with `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA busy_timeout=5000`.
- **Migrations:** Idempotent `Base.metadata.create_all(bind=_ENGINE)` plus safe additive `ALTER TABLE` / index migrations in `init_db()` (`users.auth_provider`, `users.google_sub`, `household_profiles.owner_user_id`, `community_reports.author_user_id`, `action_logs.duration_minutes`).
- **Relationships / Foreign Keys / Retention:** `sessions.user_id` and `household_profiles.owner_user_id` enforce `ForeignKey("users.id", ondelete="CASCADE")`. `historical_observations` deduplicates per `(station_name, observed_hour_ist)`.

| Table (`ORM Class`) | Primary Key & Indexes | Key Columns | Live Docker Snapshot (`2026-12-05`) | Notes |
| :--- | :--- | :--- | :---: | :--- |
| `users` (`UserRow`) | PK `id`, Unique Indexes `email`, `google_sub` | `id`, `email`, `password_hash`, `display_name`, `auth_provider`, `google_sub`, `is_active`, `created_at`, `updated_at` | `0` | Supports `local` (Argon2id) and `google` (`!google-oauth-only` + `google_sub`). |
| `sessions` (`SessionRow`) | PK `id`, FK/Index `user_id`, Unique `token_hash`, Index `expires_at` | `id`, `user_id`, `token_hash`, `csrf_token`, `created_at`, `expires_at`, `revoked_at` | `0` | Stores SHA-256 digests only; supports token rotation and revocation. |
| `auth_rate_limits` (`AuthRateLimitRow`) | PK `bucket_key` | `bucket_key`, `window_started_at`, `attempt_count`, `blocked_until` | `0` | Persistent 15-minute auth abuse window tracking. |
| `household_profiles` (`ProfileRow`) | PK `profile_id`, FK/Index `owner_user_id` | `profile_id`, `owner_user_id`, `payload_json`, `updated_at` | `1` | Legacy unowned `"default_mumbai_family"` preserved (`owner_user_id=NULL`, inaccessible to new users). |
| `action_logs` (`ActionLogRow`) | PK `id`, Index `profile_id` | `id`, `profile_id`, `action_id`, `occurrences`, `distance_km`, `replaced_mode`, `chosen_mode`, `duration_minutes`, `created_at` | `0` | Stores action logs for exposure & CO2e accounting. |
| `community_reports` (`CommunityReportRow`) | PK `id`, Indexes `city_id`, `author_user_id` | `id`, `city_id`, `author_user_id`, `neighborhood`, `observation_type`, `severity`, `note`, `created_at` | `0` | Tracks author ownership (`author_verified` derived from `author_user_id`). |
| `iot_indoor_readings` (`IoTIndoorRow`) | PK `id`, Index `profile_id` | `id`, `profile_id`, `pm25`, `co2_ppm`, `temperature_c`, `humidity_pct`, `created_at` | `0` | Validated finite non-negative `pm25`; missing `sensor_model`/`tolerance_pct`. |
| `historical_observations` (`HistoricalObservationRow`) | PK `id`, Indexes `station_name`, `city_name`, `observed_hour_ist` | `id`, `station_name`, `city_name`, `provider`, `latitude`, `longitude`, `pm25`, `naqi`, `temperature_c`, `humidity_pct`, `wind_speed_kmh`, `observed_hour_ist`, `created_at` | `487` | Logged during live `/api/air-quality/*` requests; ready for future physical-sensor calibration. |

---

## 11. Testing and Quality Assurance

- **Backend Test Suite (`backend/tests/`):** **12 test files, 90 test functions**, `0` skipped tests:
  - `test_core.py` (domain NAQI, validator, freshness, WHO 24h, ODE mass-balance conservation, RAG TF-IDF, cache, rate limiter, mocked OpenAQ, location hierarchy)
  - `test_fallback_math.py` & `test_predictor_observability.py` (XGBoost artifact load/failure/fallback logging & identity)
  - `test_milestone1_wp1.py`, `test_milestone1_wp3.py`, `test_milestone1_wp4.py` (WAQI gas inversion, forecast transparency, auth & mutation security)
  - `test_milestone2_wp5.py`, `test_milestone2_wp6.py`, `test_milestone2_wp7.py`, `test_milestone2_wp10.py`, `test_milestone2_wp11.py` (routine planner & impact logging, route provenance, Argon2id/CSRF/ownership + Google Sign-In, RAG groundedness/cache keys, Docker/Nginx/requirements invariants + real `pm25_forecaster.joblib` inference)
  - `test_data_integrity_wp12.py` (December `YTD` detection, matched calendar-day annual windows, partial-month detection, unrounded PM2.5 YoY %, CO 4-decimal precision & unverified-unit gating, 24h/8h CPCB averaging compliance & spot exclusion, historical 8h CO/O3 rolling & date labels, selected-location vs. station coordinate separation).
- **Frontend Helper Tests (`frontend/src/utils/`):** **5 suites, 17 test functions** (`authSession.test.js`, `dataIntegrity.test.js`, `forecastIdentity.test.js`, `routeComparisonView.test.js`, `sustainableActionPayload.test.js`).
- **Latest Verified Run (`2026-12-05`, WP12 Data-Integrity Release):**
  - `pytest -q tests/` -> **`90 passed, 5 warnings in 56.70s`** (known warning: `Pandas4Warning` on `Series.dt.dayofweek` in `features.py:77`).
  - `node --test src/utils/*.test.js` -> **`17 passed, 0 failed`**.
  - `npm run build` (`vite v6.4.6`) -> **`2055 modules transformed`, built cleanly in 35.05s**.
  - Live Docker verification: `docker compose up -d --build --wait` succeeded (`backend` and `web` healthy; `http://localhost/` = `200`, `http://localhost/api/health` = `200`, `http://localhost/api/auth/google/config` = `200`, `xgboost-cpu==3.4.1` verified in-container).
- **Remaining Untested Paths:** No browser E2E suite (`Playwright`/`Cypress`) or mocked tests for `cpcb_ogd_client.py` / `open_meteo_client.py` HTTP error permutations yet.

---

## 12. Dependencies, Deployment and Runtime

- **Verified Runtime Environments:**
  - Docker `backend` (`python:3.12-slim` + `libgomp1`): `xgboost-cpu==3.4.1`, `scikit-learn==1.9.1`, `scipy==1.18.1`, `numpy==2.5.5`, `pandas==3.1.2`, `fastapi==0.165.2`, `uvicorn==0.55.0`, `pydantic==2.14.4`, `google-genai==3.7.0`, `google-auth==2.63.3`, `argon2-cffi==25.1.0`.
  - Docker `web`: `node:22-alpine` builder → `nginx:1.27-alpine` (`react ^19.0.0`, `vite ^6.0.0`, `@tailwindcss/vite ^4.0.0`, `recharts ^2.15.0`, `leaflet ^1.9.4`, `react-leaflet ^5.0.0`, `lucide-react ^0.460.0`).
- **Production Requirements (`backend/requirements.txt`, 16 entries):** Excludes `pytest` (moved to `backend/requirements-dev.txt`), pins **`xgboost-cpu==3.4.1`** (omits `197 MB` `nvidia-nccl-cu13`), and includes `argon2-cffi>=23.1.0`.
- **Docker Compose (`docker-compose.yml`):** `backend:8000` (`127.0.0.1:8000:8000`, `UVICORN_WORKERS=1`, quoted `CMD`, non-root `appuser`, `./data:/app/data`, `./ml_artifacts:/app/ml_artifacts:ro`) + `web:80` (Nginx reverse proxy with `limit_req 20r/s burst=30`). See [`DOCKER_AND_KALI_IMPLEMENTATION_GUIDE.md`](DOCKER_AND_KALI_IMPLEMENTATION_GUIDE.md) for diagrams and operational commands.

---

## 13. Technical Risks and Research Limitations

| Severity | File & Symbol / Line(s) | Technical Explanation | Current Status (`2026-12-05`) |
| :--- | :--- | :--- | :--- |
| **Resolved (WP1–WP12)** | `requirements.txt`, `Dockerfile`, `waqi_client.py`, `openaq_client.py`, `open_meteo_client.py`, `naqi.py`, `validator.py`, `aggregator.py`, `auth.py`, `main.py`, `cache.py`, `DashboardScreen.jsx`, `dataIntegrity.js` | Missing `xgboost-cpu==3.4.1`, Docker quoted `CMD`, WAQI gaseous EPA inversion, CPCB 24h/8h averaging-window gating (no spot mixing), CO 4-decimal precision & unverified-unit gating, December `YTD` + partial-month flags, unrounded PM2.5 YoY %, historical 8h CO/O3 rolling & date range labels, selected-location vs. station coordinate separation, Argon2id + Google Sign-In + CSRF auth, and Redis cooldown retry. | **Fixed & covered by 90 backend pytest tests + 17 frontend tests + `vite build`.** |
| **Open (ML Scope)** | `ml_artifacts/forecaster_metrics.json`, `train_forecaster.py` | `v2.0.0` `+24h` LOCO mean (`9.60`) trails persistence (`9.55`) when held-out Delhi (`25.31` vs `22.25`) is unseen; training uses CAMS/ERA5 gridded archives, not physical CPCB stations. | Documented transparently in UI, `README.md`, and `forecaster_metrics.json`; `historical_observations` (`487` rows) is collecting ground logs for future calibration. |
| **Open (Physics Calibration)** | `backend/app/engines/indoor_advisor.py`, `iot_indoor_readings` | Analytical ODE is mathematically exact (`<1e-9` conservation) under constant-input assumptions, while default room volume/deposition parameters (`V=120 m³`, `k_dep=0.40 h⁻¹`) lack paired residential sensor calibration. | Labeled explicitly as illustrative scenario estimate (`±30%`); `sensor_tolerance_pct` / model calibration deferred until paired ESP32 co-location data. |
| **Open (Optional Infra)** | `backend/app/engines/route_scorer.py`, `frontend/` | Real road-network routing requires configuring `ROUTING_PROVIDER` (`OSRM` / `OpenRouteService`); no automated Playwright browser E2E suite exists yet (frontend has 4 `node --test` helper suites + `vite build`). | Route availability stays explicitly gated when no provider is configured; UI verified manually in Docker. |

---

## 14. Research and Scientific Validity

| Topic | 1. What Code Implements | 2. What Stored Data Demonstrates | 3. What Project / UI / README Claims | 4. What Still Needs External Validation |
| :--- | :--- | :--- | :--- | :--- |
| **CPCB NAQI Calculation** (`naqi.py`) | Piecewise-linear CPCB breakpoints across 7 pollutants; enforces `>= 3` pollutants incl. PM2.5/PM10. | Unit tests verify breakpoints, `>=3` rule, and PM10 prominence (`140.4 -> ~127`). OpenAQ fetches 24h rolling PM avg (`>=6h`). | "Official CPCB NAQI"; distinguishes Live vs Delayed vs Forecast vs Unavailable. | OGD CPCB & WAQI fallback timeframes (instant vs 24h/8h rolling averages & WAQI gas `iaqi` units) need verification against CPCB CAAQMS logs. |
| **PM2.5 vs AQI Distinction** (`schemas.py`, `DashboardScreen.jsx`) | Stores NAQI (`0–500`), category, prominent pollutant, and physical concentrations (`µg/m³` / `mg/m³`) separately; WHO ratio uses 24h `15 µg/m³`. | Verified via `test_who_24h_ratio_and_cpcb_pm10_prominence` (`49.26 / 15.0 = 3.3×`). | Displays both 24h CPCB NAQI and WHO 24h `15 µg/m³` comparison cleanly. | WAQI regional map uses PM2.5-only EPA inversion -> CPCB sub-index proxy (`waqi_client.py:155`). |
| **Outdoor ML Forecast Evaluation** (`train_forecaster.py`) | 28 causal features (`<=t`), chronological `70/15/15` split + 7-city LOCO CV comparing XGBoost/RF/LinReg/Persistence across Absolute vs Delta. | Beats persistence chronologically at `+1h/+6h/+24h` and LOCO at `+1h/+6h`; `+24h` LOCO trails when Delhi is held out (`9.60 vs 9.55`). | UI card reports exact v2 (`2024–2026`) & v1 metrics + explicit CAMS/ERA5 & Delhi LOCO limitations (`README.md` still stale on HistGB). | **Generalization to physical CPCB ground-station telemetry** (currently only CAMS/ERA5 gridded reanalysis validated) and operational noisy weather forecasts. |
| **Exposure vs. Inhaled Dose** (`exposure.py`) | Deterministic `E_rel = sum(C * env * t * f_act * (1 - eta_mask))` using assumed multipliers (`rest=1.0..vigorous=2.8`, `N95=0.85`). | Verified mathematically by `test_exposure_and_impact_blank_until_logged`. | Explicitly labeled `"relative exposure-risk indicator, not clinical dose"` in UI/schemas. | Empirical respiratory minute-ventilation calibration and corridor micro-environment measurements. |
| **Indoor Mass-Balance Estimator** (`indoor_advisor.py`) | Exact analytical integration of $dC_{\text{in}}/dt = P\lambda C_{\text{out}} + S/V - (\lambda + k_{\text{dep}} + k_{\text{filter}})C_{\text{in}}$ using rated `CADR/V`, `-expm1`, `total_loss==0.0`. | Unrounded 3-term conservation verified `<1e-9`; synthetic ML artifacts removed (`indoor_estimator_meta.json`). | Explicitly labeled scenario estimate (`±30%` illustrative), separated from `measured_indoor_pm25_ug_m3`. | **Empirical physical calibration** of $V$, $\lambda$, $P$, $S$, $k_{\text{dep}}$, and mixing efficiency against real instrumented Indian homes (`iot_indoor_readings` has `0` rows). |
| **Sensor Calibration & Accuracy** (`indoor_advisor.py`, `main.py`) | `_validate_finite_non_negative` rejects invalid floats; `sensor_tolerance_pct` only honored at solver level; unsupported in API/UI. | `iot_indoor_readings` has 0 rows & no tolerance column. | UI/API state tolerance is unavailable without calibration specs (no universal `±10%`). | Physical low-cost PM2.5 sensor (e.g., PMS5003/ESP32) co-location calibration curves & RH artifacts. |
| **CO₂e vs Exposure** (`sustainability.py`, `impact.py`) | Separates `goal_type` (`exposure`, `emission`, `both`) and uses published emission factors (`petrol_car=0.171..metro=0.028 kg/pkm`). | Tested for blank default & single commute math (`test_core.py`). | Explains emission savings vs exposure reductions separately. | Hardcoded frontend action logging (`SustainableScreen.jsx`) undermines empirical logged tracking accuracy. |
| **Health Recommendations & Thresholds** (`aggregator.py`, `indoor_advisor.py`) | Band thresholds (`PM2.5 >= 60/90/120`, `NAQI >= 101/201/301`) trigger behavioral text + `scientific_corpus.json` citations. | Tested qualitatively in `test_indoor_advisor...` & `test_rag_retriever...`. | Disclaims `"Not medical advice"`. | Clinical validation with vulnerable cohorts (`asthma`, `COPD`, pediatrics) & local air-conditioning/housing typologies. |

---

## 15. Cross-Module Dependency and Data Lineage

| User-Visible Metric / Output | External Source | Ingestion Client | DB Storage / Cache | Processing & Engine / Model | API Endpoint (`Handler`) | Frontend UI Component |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Outdoor Current PM2.5** | OpenAQ v3 / OGD CPCB / WAQI / Open-Meteo CAMS | `openaq_client` (`24h` `/hours` avg if `>=6h` valid; else spot), `cpcb_ogd_client`, `waqi_client` (EPA inv.), `open_meteo_client` | Redis/L1 (`600s`) + `historical_observations` (`pm25`) | `validator.validate_pollutants` -> `aggregator._fetch_overview` (`Tier 1 > 2 > 3`) | `GET /api/air-quality/{city_id}` or `/coords` | `DashboardScreen.jsx` (Hero `24h Avg` + `Latest Spot` + Card #1) |
| **Outdoor CPCB NAQI** | Same pooled pollutants | Same as above (`pm25, pm10, no2, so2, co, o3, nh3`) | Cached inside `AirQualityOverview` JSON (`600s`) | `naqi.compute_cpcb_naqi(..., enforce_min_pollutants=True)` (⚠️ WAQI gas units not inverted!) | `GET /api/air-quality/{city_id}` or `/coords` | `DashboardScreen.jsx` (`aq.naqi`, `naqi_category`, `0-500` bar) |
| **+1h / +6h / +24h ML Forecast** | Open-Meteo CAMS (`past_days=1`) + Weather (`/v1/forecast`) | `open_meteo_client.fetch_open_meteo_context` | `pm25_forecaster.joblib` (loaded once); API output cached `600s` | `features.build_forecast_features` -> `predictor.predict_pm25_horizons` (`XGBoost delta` on CAMS lags) | Same `AirQualityOverview.ml_forecast` | `DashboardScreen.jsx` (`Trained ML Forecast` panel) |
| **Historical Graph (24h/7d/30d)** & **2023–2026 YTD Trends** | Open-Meteo CAMS Archive (`modeled grid`) | `open_meteo_client.fetch_open_meteo_history` / `_monthly_trends` | Cache (`1800s` / `21600s`); no DB storage | `compute_cpcb_naqi(enforce_min=False)` / `Jan–Nov` matched YTD window | `GET /api/air-quality/history`, `/monthly-trends` | `DashboardScreen.jsx` (Recharts Line/Bar & Annual Trend card) |
| **Indoor Measured PM2.5** | User/ESP32 IoT POST | `main.py:ingest_iot_reading` (scalar `pm25`, no auth/tolerance) | `iot_indoor_readings` (SQLite) | `database.get_latest_iot_pm25` -> `indoor_advisor.assess_indoor_air` (`headline` + `measured_indoor_pm25_ug_m3`) | `POST /api/iot/indoor` → `POST /api/action-plan` | `IndoorScreen.jsx` (`Measured Current Indoor Sensor`, `0` min bound) |
| **Indoor Predicted PM2.5 (`1h` ODE)** & **Purifier Benefit** | Outdoor PM2.5 (`Tier 1/2`), `HouseholdProfile`, optional IoT `C(0)` | `aggregator` + `database` | Profile in `household_profiles` | `indoor_advisor.solve_mass_balance_scenario` (`_solve_analytical_ode` + counterfactual `k_filter=0`) | `POST /api/action-plan` (`CleanAirActionPlan.indoor_assessment`) | `IndoorScreen.jsx` (`Modeled 1h Scenario Forecast`, 3-term cards, separate `Estimated purifier benefit` block) |
| **Exposure Estimate & Routine Advice** | `aq.hourly_forecast` (CAMS) + Indoor PM2.5 (`estimated_indoor_pm25`) | Same as above | Profile in `household_profiles` | `routine_planner._plan_for_member` + `exposure.compute_slot_exposure` (`0.80` hardcoded indoor improvement!) | `POST /api/action-plan` | `RoutineScreen.jsx` (`member_plans` cards & slots) |
| **Route Exposure Comparison** | Current `aq.pollutants.pm25` + synthetic multipliers | `aggregator` | None | `route_scorer.evaluate_routes` (**synthetic** speed/exposure factors, no real GIS) | `POST /api/routes/compare` | `RoutineScreen.jsx` (route cards + hardcoded offset polylines) |
| **Impact Tracker (`CO2e` & Exposure Mitigated)** | Logged actions + `member_plans` exposure diff | `SustainableScreen` (**hardcoded payload!**) -> `POST /api/impact/log` | `action_logs` (SQLite) | `impact.compute_impact_summary` (`EMISSION_FACTORS_KG_PER_PKM`) | `GET/POST/DELETE /api/impact/*` | `ImpactScreen.jsx` (`has_sufficient_data` KPI cards) |
| **RAG / AI Assistant Response** | Live `aq` + `plan` + `scientific_corpus.json` (`10` chunks) + Gemini (opt.) | `_resolve_aq`, `retriever.search` (TF-IDF) | Chat cache (`180s`, ⚠️ ignores `liveCoords`!) | `assistant.answer_clean_air_question` (`gemini-2.5-flash` or `_deterministic_grounded_reply`) | `POST /api/chat` | `ChatScreen.jsx` (QA bubble + 3 citation cards) |
| **Regional Map & Location Hierarchy** | OpenAQ, CPCB OGD, WAQI Bounds, India Post, OSM Nominatim | `location_hierarchy.py`, providers | `cache_set` (`24h` geo/pincode); `CommunityReportRow` (**no DB lat/lon!**) | `haversine_km`, EPA sub-index proxy (WAQI bounds), frontend jitter for community pins | `/api/locations/*`, `/api/geocode`, `/api/community/*` | `LocationPicker.jsx`, `AirQualityMap.jsx`, `DashboardScreen.jsx`, `CommunityScreen.jsx` |

---

## 16. Final Reviewer Handoff

### A. Verified Architecture Summary
`VayuMitra` is a production-hardened FastAPI + React/Vite decision-support web platform combining live multi-provider outdoor AQI aggregation (`CPCB OGD`, `OpenAQ v3` with 6h sensor staleness & 24h PM averaging, `WAQI` with EPA gaseous inversion, `Open-Meteo CAMS/Weather`), a trained multi-year `v2.0.0` `XGBoost` delta outdoor PM2.5 forecaster (`177,240` hourly CAMS/ERA5 rows across 7 cities running on `xgboost-cpu==3.4.1`), an explicit analytical single-zone ODE indoor air quality estimator, Argon2id + Google Identity Services OAuth2 cookie/CSRF authentication with per-user SQLite WAL ownership isolation, a TF-IDF RAG + optional Gemini assistant, and a verified two-container Docker Compose stack (`backend` + Nginx `web`). Remaining open items are hardware/external-data dependent: paired residential ESP32 indoor calibration, long-term physical CPCB retraining once `historical_observations` accumulates multi-year telemetry, and optional live road-network routing configuration.

### B. Top 20 Critical Files to Read First (Ranked)
1. `backend/app/main.py` — Complete HTTP surface, middleware, rate limits, lifespan, and endpoint orchestration.
2. `backend/app/engines/indoor_advisor.py` — Complete mathematical ODE mass-balance solver, validation, conservation, and sensor/prediction separation.
3. `backend/app/data_providers/aggregator.py` — 3-tier fallback logic, station pooling, WHO 24h guideline calc, and SQLite observation logging.
4. `backend/app/ml/features.py` — Exact 28 causal features shared between offline training and live inference.
5. `backend/app/ml/train_forecaster.py` — Multi-year dataset construction, Absolute vs Delta comparison, Chronological & LOCO evaluation, `v1` backup gate.
6. `backend/app/ml/predictor.py` — Runtime artifact loading (`pm25_forecaster.joblib`), CAMS-only feature extraction, and fallback logic.
7. `ml_artifacts/forecaster_metrics.json` — Stored ground truth metrics (`v2.0.0` Chronological Test, 7-city LOCO, preserved `v1.0.0` benchmark, limitations).
8. `backend/app/schemas.py` — Authoritative Pydantic v2 request/response contracts (including legacy `estimated_indoor_pm25` vs `predicted_indoor_pm25_ug_m3`).
9. `backend/app/data_providers/openaq_client.py` — Per-sensor 6h freshness filtering, `ppb -> ug/m3` unit conversion, and `/hours` 24h CPCB averaging.
10. `backend/app/engines/naqi.py` — Official CPCB piecewise-linear NAQI calculator and `>= 3` pollutant validity enforcement.
11. `backend/app/data_providers/open_meteo_client.py` — CAMS/Weather context, 24h/7d/30d history, and `2023–2026 YTD (Jan–Nov matched)` annual trend math.
12. `backend/tests/test_core.py` — All 14 executable backend unit, physics conservation, unit conversion, and FastAPI endpoint tests.
13. `frontend/src/components/DashboardScreen.jsx` — Primary data rendering, WHO/CPCB/CAMS labels, ML/Physics cards, and charts.
14. `frontend/src/components/IndoorScreen.jsx` — Household inputs, IoT (`min="0"`), measured-vs-predicted UI, ODE terms & counterfactual purifier display.
15. `frontend/src/App.jsx` — Global state management, live GPS, hierarchical picker integration, and API bundle fetching.
16. `backend/app/rag/assistant.py` & `backend/app/rag/retriever.py` — TF-IDF retriever, Gemini threadpool call, prompt rules, cache key, deterministic fallback.
17. `backend/app/db/database.py` — SQLite WAL configuration, ORM tables (`iot_indoor_readings`, `historical_observations`, etc.), CRUD.
18. `backend/app/engines/routine_planner.py` & `backend/app/engines/exposure.py` — Multi-member schedule optimization and exposure multipliers.
19. `backend/app/data_providers/waqi_client.py` & `cpcb_ogd_client.py` — Supplementary ground feeds (note WAQI gaseous `iaqi` unit risk).
20. `backend/requirements.txt`, `docker-compose.yml`, `nginx/nginx.conf` — Runtime packaging and reverse-proxy deployment boundaries (including missing `xgboost`).

### C. Current Implementation Status Summary
- **Implemented & Verified Across WP1–WP11 + Google Sign-In (`83` backend pytest tests + live Docker Compose):**
  - First-party Argon2id + Google Identity Services OAuth2 ID-token authentication (`auth.py`), SHA-256 `HttpOnly` session cookies, `X-CSRF-Token`, per-user ownership isolation, and gated IoT ingestion (`ENABLE_IOT_INGESTION` + `IOT_DEVICE_TOKEN`).
  - Official CPCB NAQI engine, physical validator, WAQI gaseous `iaqi` EPA inversion, explicit forecast identity (`XGBoost` vs `anchored_cams_meteorology_baseline`), ODE mass-balance conservation + `routine_planner` physics sync, interactive/typed sustainable action payloads, strict route provenance, RAG groundedness + location/IoT cache isolation, Redis cooldown reconnect, and production Docker (`xgboost-cpu==3.4.1`, non-root `appuser`, `UVICORN_WORKERS=1`, quoted `CMD`).
- **Open Research & External-Validation Boundaries:**
  - Physical residential validation of Indoor ODE parameters (`V`, `k_dep`, `lambda`, `P`, `S`) against instrumented homes.
  - Multi-year physical CPCB ground-station retraining once `historical_observations` accumulates long-horizon station data (currently `487` rows; `v2.0.0` is validated on CAMS/ERA5 grids).
  - Optional external routing provider (`ROUTING_PROVIDER` / OSRM / OpenRouteService) for real road-network route scoring, plus browser E2E testing (`Playwright`).

### D. Engineering Work Completed Since Initial `2026-11-27` Audit
1. **[Resolved]** `xgboost-cpu==3.4.1` pinned in `backend/requirements.txt` (omits `197 MB` `nvidia-nccl-cu13`), `python -m pip check` enforced in `backend/Dockerfile`, and quoted `CMD` args fixed container startup.
2. **[Resolved]** WAQI gaseous sub-index inversion (`no2`, `so2`, `o3`, `co`), forecast identity transparency (`model_name`), Argon2id/Google Sign-In/CSRF auth, gated/bounded `POST /api/iot/indoor`, RAG location/IoT cache keys, Redis cooldown retry, `SustainableScreen.jsx` typed payloads, and `Pandas4Warning` / stale copy updates.
3. **[Open / Hardware-Dependent]** Empirical indoor ESP32 calibration, long-term physical CPCB ground-station retraining, and optional external road-network routing provider configuration.

### E. Unverified Claims
- **Physical validity of the Indoor ODE in real urban Indian homes:** Mathematical conservation & boundary behavior are proven, **not** empirical accuracy (`V=120 m³`, `k_dep=0.40 h⁻¹`, `lambda`, `P`, `S` lack paired residential sensor validation).
- **Generalization of Outdoor ML to physical CPCB ground stations:** Metrics (`1.58`, `6.14`, `7.89 µg/m³`) hold strictly on smooth CAMS/ERA5 gridded reanalysis data using issuance-hour ERA5 meteorology; accuracy against noisy CPCB ground stations and operational noisy weather forecasts is unverified.
- **Gemini LLM numerical faithfulness:** Guarded by prompt instructions only; zero automated output fact-checking against prompt figures exists.
- **Frontend UI & Cross-Browser Behavior:** Zero automated frontend tests (`vitest`/`playwright`) exist in the repository.

### F. Recommended Next Steps (Targeted, No Unnecessary Rewrites)
1. Add `xgboost>=3.0.0` to `backend/requirements.txt` and `ge=0.0, allow_inf_nan=False` to `IoTReadingInput.pm25`.
2. Fix WAQI gaseous sub-index inversion (or omit unverified gas `iaqi` fields) in `waqi_client.py`.
3. Add `TestClient` integration tests covering `/api/action-plan`, `/api/iot/indoor`, `/api/routes/compare`, `/api/impact/log`, `/api/chat`, and `predict_pm25_horizons` loading `v2.0.0` `pm25_forecaster.joblib`.
4. Fix `SustainableScreen.jsx` commit parameters and `assistant.py` cache key hash.
5. Continue logging physical CPCB stations (`historical_observations`) toward future physical-sensor residual/calibration evaluation, and collect paired indoor ESP32 + outdoor CPCB measurements before claiming empirical indoor validation.

### G. Questions for the Independent Reviewer
1. Given that `v2.0.0` `XGBoost delta` beats persistence chronologically (`+1h/6h/24h`) and on LOCO (`+1h/6h`), while `+24h` LOCO trails specifically when extreme Delhi smog (`25.31` vs `22.25`) is excluded from training, should `+24h` remain active for known cities with an OOD regime caveat, or be dampened toward persistence when `pm25` exceeds regional bounds?
2. Should `total_loss == 0.0` vs tiny positive $L \in (0, 10^{-16})$ have any additional underflow protection in `indoor_advisor.py`, or is the `-math.expm1` branch sufficient?
3. For `IndoorAssessment.estimated_indoor_pm25` legacy consumers (`routine_planner.py` exposure baseline), is using current `measured_indoor_pm25` (when present) vs modeled `1h` `predicted_indoor_pm25` preferred for daily exposure estimation?
4. Should uncalibrated sensor tolerance capture (`sensor_tolerance_pct` + sensor model) be added to `POST /api/iot/indoor` now, or remain deferred until physical IoT hardware pairing?
