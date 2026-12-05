# Urban Air Quality Assistant — Master Architecture & Implementation Plan

> **Positioning Statement (USP):** *From AQI Awareness to Personal Air Quality Action Intelligence* — an AI-powered, location-aware, and lifestyle-aware decision-support system that converts real-time environmental data into affordable daily routines, indoor pollution interventions, and measurable personal & environmental impact for families and communities.

---

## 1. Problem Statement Analysis

### 1.1 Core Gap in Existing Applications
Typical air-quality apps stop at reporting numbers and generic warnings (*"AQI is 350 — stay indoors, wear an N95 mask"*). They fail to answer the practical, daily questions urban families actually face:
- When should I leave home or exercise to avoid peak pollution?
- Is it safer to exercise indoors or outdoors today?
- How do I reduce indoor pollution without buying an expensive air purifier?
- Is opening windows right now helping or making indoor air worse?
- Which commute route or transport mode lowers exposure and emissions?
- What realistic changes can my household make within our budget?
- How much pollution exposure and emissions did our choices actually avoid?

### 1.2 Three Interconnected Problems Solved
1. **Awareness:** Understand local outdoor & indoor air pollution conditions with transparent data provenance.
2. **Action:** Generate practical, budget-aware daily routines, indoor interventions, and sustainable swaps tailored to each family member.
3. **Impact:** Quantify and clearly explain the direct effect of actions—explicitly separating **personal exposure reduction** from **environmental emission reduction** (one action does not automatically optimize both).

### 1.3 Three Core Intelligence Dimensions
- **A. Outdoor Pollution Intelligence:** Real-time AQI (India NAQI), PM₂.₅, PM₁₀, NO₂, SO₂, CO, O₃, meteorology, station distance, hotspots, and +1h / +6h / +24h forecasts.
- **B. Indoor Exposure Management:** Window-opening timing, cooking exhaust & fuel guidance, incense/dust source control, budget-tiered filtration (including DIY options), and optional IoT sensor integration.
- **C. Behaviour & Sustainability Intelligence:** Pollution-aware scheduling, exposure-optimized routing, Free/Low-cost/Investment swaps, habit commitments, and transparent CO₂e & exposure impact tracking.

### 1.4 Central Deliverable
Everything in the system—monitoring, ML forecasting, indoor modeling, routing, RAG, and impact math—converges on one central output: **a Personalized Daily Clean Air Action Plan** tailored to the household and dynamically updated as pollution or weather changes.

---

## 2. Research Foundation, Gaps & Novelty Matrix

### 2.1 Key Literature Supporting the Design
| Study / Source | Core Finding | How It Shapes Our System |
| :--- | :--- | :--- |
| **Thakur & Patel (2023)**, *Indoor Air Quality in Urban India* (*Environ. Sci. Technol. Lett.*) | Indoor air quality in Indian homes is under-measured; staying indoors does not guarantee safety due to infiltration, gas/LPG cooking, and incense. | **Smart Indoor Air Quality Advisor** that evaluates outdoor infiltration alongside indoor sources, exhaust, and ventilation. |
| **WHO (2024)**, *Personal interventions and risk communication* & *Personal-level actions* | Exposure depends on location, time of day, duration, activity intensity, and vulnerability; LMIC/India evidence on feasibility is limited. | **Personal Exposure Estimator** weighted by schedule, activity intensity, and family roles, with India-specific affordability tiers. |
| **Multimodal Routing Framework (2022)** (*ScienceDirect*) | Standard navigation optimizes distance/time, ignoring pollutant concentration along congested roads. | **Pollution-Aware Journey Planner** scoring routes on travel time vs. estimated exposure ($E_{\text{relative}} = \sum C_i \times t_i$). |
| **CEEW**, *Reducing India's Air Pollution by Changing Mass People Behaviours* | Information alone rarely shifts transport or household energy behavior; nudges, commitments, and feedback loops are needed. | **Behaviour Change & Impact Engine** tracking committed actions, completion, and cumulative impact. |
| **Neuro-Air (2026)**, *Multi-agent AI for end-to-end air quality analysis* (*npj Clean Air*) | General LLMs risk scientific hallucinations; reliable AI assistants combine real-time data, deterministic analytics, retrieval, and explanation. | **Hybrid Architecture** separating deterministic math/ML from Gemini + evidence-grounded RAG with citations. |

### 2.2 Consolidated Research Gap Matrix
| Existing Limitation | Identified Gap | Our Proposed Innovation | Priority |
| :--- | :--- | :--- | :--- |
| AQI-focused apps | No routine-specific guidance | **Adaptive Daily Clean Air Action Plan** | Must-have |
| Limited indoor focus | Indoor sources & infiltration ignored | **Indoor Air Quality Advisor** | Must-have |
| Generic precautions | Different people have different exposure | **Personal Exposure Estimator** | Must-have |
| General chatbots | Scientific hallucinations & no sources | **Evidence-Grounded RAG Assistant** | Must-have |
| Generic eco-tips | No measurable feedback or habit loop | **Impact Intelligence Engine & Habit Coach** | Must-have |
| One-size-fits-all advice | Affordability barriers ignored | **3-Tier Budget Recommender (Free / Low / Investment)** | Must-have |
| Distance-based routing | Exposure along congested corridors ignored | **Pollution-Aware Route Planner** | Extension |
| Individual-only view | No neighborhood/school coordination | **Community Air Quality Intelligence** | Extension |
| Area-level reporting | Hyperlocal uncertainty hidden | **Station Distance, Freshness & Confidence Badges** | Must-have |

---

## 3. Multi-Source Dataset Strategy

Instead of a single monolithic dataset, the project uses a **6-dataset + primary survey** architecture targeting **~250K–500K combined outdoor and indoor observations** across **5 Indian cities** (*Delhi, Mumbai, Pune, Bengaluru, Nashik*).

### 3.1 Dataset Inventory & Target Scale

| Dataset | Purpose | Primary Sources | Key Features & Labels | Initial Target Volume |
| :--- | :--- | :--- | :--- | :--- |
| **A. Outdoor Air Quality** | Historical ML training + live ground readings | **India Air Quality Database (xKDR)** (~447M hourly rows, 647 stations, 2009–2026); **CPCB / OGD India**; **OpenAQ v3** | `timestamp` (IST), `station_id`, `city`, `lat`, `lon`, `PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`, `NH3`, `AQI`, `AQI_category` (6 CPCB bands). Target: `PM2.5_next_1h/6h/24h` | **150K–400K** hourly records (5 cities × 4 stations × 2–3 yrs; ~20–100 MB) |
| **B. Meteorological Data** | Weather drivers & inversion context for forecasting | **Copernicus ERA5** (historical 0.25° hourly); **Open-Meteo** (live, historical archive & CAMS AQ forecast) | `timestamp`, `temperature_2m`, `relative_humidity`, `wind_speed_10m`, `wind_direction_10m`, `surface_pressure`, `precipitation`, `cloud_cover` | **20K–50K** hourly records/city (~17,520 hrs for 2 yrs; ~5–25 MB) |
| **C. Indoor Air Quality** | Indoor dynamics, source patterns & next-hour indoor risk | **DALTON (IIT Kharagpur UbiNet)** (30 sites, 89.1M samples, 3,957 activity labels); Optional **ESP32 + PMS5003/7003 + SCD40** | `site_id`, `room_type`, `PM1`, `PM2.5`, `PM10`, `CO2`, `VOC`, `NO2`, `CO`, `temp`, `humidity`, `activity` (*Cooking, Cleaning, Sleeping, Outdoor air entering, Occupancy, Unknown*). Target: `indoor_PM25_next_hour`, `indoor_risk_category` | **50K–200K** records (5–10 summer+winter sites; ~10–100 MB) |
| **D. Traffic & Mobility** | Pollution-aware journey comparison | **OpenStreetMap / Overpass Turbo** + optional traffic/routes API | `road_id`, `lat`, `lon`, `road_type`, `road_length`, `traffic_speed`, `traffic_volume`, `vehicle_type`, `travel_time`, `roadside_PM25`. Score: $R = \alpha T + \beta E$ | **5K–20K** road segments (~5–30 MB) |
| **E. Household & Lifestyle + Custom Survey** | Personalization & prototype validation | Onboarding form + **Original Household Survey (30–50 participants + 20–30 edge cases)** | `household_size`, `city`, `age_group`, `occupation`, `commute_mode`, `commute_duration`, `outdoor_activity`, `activity_time`, `cooking_fuel`, `kitchen_exhaust`, `air_purifier`, `window_type`, `budget`, `road_proximity` | **50–100+** structured profiles (< 1 MB) |
| **F. Scientific Knowledge & Emission Factors** | Evidence-grounded RAG & transparent impact math | **WHO (2024)**, **CPCB NAQI & rules**, **MoEFCC**, **IIT/CEEW papers**, **IPCC**, **CEA**, transport emission reports | `document_id`, `title`, `content`, `topic`, `source`, `publication_year`, `recommendation_type`, `evidence_level`, `page_number` | **50–100** curated docs → **500–2,000** chunks (~50–300 MB) |

### 3.2 Dataset Preparation & Validation Rules
1. **No zero-imputation:** Never convert missing pollutant readings to `0`.
2. **Timezone consistency:** Normalize all timestamps to **IST (`Asia/Kolkata`)**.
3. **Deduplication & unit normalization:** Standardize units ($\mu\text{g/m}^3$, $\text{mg/m}^3$ for CO) and drop duplicate `(station_id, timestamp)` rows.
4. **Physical plausibility & outlier checks:** Flag negative or sensor-glitch spikes rather than silently passing them through.
5. **Chronological ML splits (Zero leakage):** Split time-series strictly chronologically: **70% train / 15% validation / 15% test** (no random shuffling).
6. **Ethical & statistical honesty:** Disclose that the 30–50 household survey is for prototype validation/usability testing, not national statistical inference; avoid collecting sensitive medical records.

---

## 4. Live Data Pipeline, Accuracy & Scientific Guardrails

### 4.1 Refresh Cadences & Caching
- **CPCB / OGD Ground Observations:** Every **10–15 min** (subject to provider updates/rate limits).
- **OpenAQ v3 Measurements:** Scheduled per API limits via `/v3/locations` and `/v3/locations/{location_id}/latest`.
- **Open-Meteo Weather:** Every **30–60 min**.
- **Open-Meteo CAMS / ML Forecasts:** Every **1–3 hours**.
- **User Recommendations:** Recomputed dynamically on meaningful pollution, weather, or profile changes.
- **Caching & Persistence:** In-memory TTL cache / Redis for hot responses + PostgreSQL (with PostGIS) or SQLite (local dev) for time-series history and user action logs.

### 4.2 Transparency & Data Freshness Labels
Every dashboard reading displays its **monitoring station name**, **distance (km)** from the user, **measurement timestamp**, and an explicit status badge:
- `Live / Recently Updated` — recent verified ground-station reading.
- `Delayed` — latest reading is stale; exact measurement timestamp displayed.
- `Forecast` — CAMS or ML model-generated future estimate.
- `Unavailable` — insufficient valid data.

### 4.3 Three-Level Fallback Hierarchy
1. **Level 1 (Ground Station):** Nearest *reliable and recent* CPCB/OpenAQ station (not blindly nearest if stale/broken).
2. **Level 2 (Atmospheric Model Estimate):** Open-Meteo CAMS model data when ground stations are unavailable—explicitly badged as *Model Estimate, not ground sensor*.
3. **Level 3 (Unavailable):** Honest disclosure + nearest regional station reference + general precautions (never invent an AQI).

### 4.4 Strict Separation of System Outputs
| Output | Authoritative Source | Never Confused With |
| :--- | :--- | :--- |
| **Current AQI & Band** | Official **CPCB NAQI** sub-index calculation (or official CPCB value) | Arbitrary PM₂.₅ scaling or ML classification |
| **Current PM₂.₅ / Pollutants** | Ground station observation (OpenAQ / CPCB) | CAMS forecast or weather variables |
| **Future PM₂.₅ (+1h / +6h / +24h)** | Trained **XGBoost/LightGBM** forecaster + CAMS | Current live reading |
| **Household Exposure** | Deterministic $E_{\text{rel}}$ engine using schedule & concentration | Clinical/medical inhaled dose |
| **Indoor PM₂.₅** | Physical IoT sensor (ESP32) **or** explicitly labeled model estimate | Direct outdoor AQI copy |
| **Recommendations & Explanations** | Deterministic rules + **Gemini + RAG** over WHO/CPCB/research | Uncited LLM guesses |

---

## 5. Tools, Frameworks, Algorithms & Mathematical Models

### 5.1 Technology Stack
| Layer | Tools & Libraries |
| :--- | :--- |
| **Frontend** | React 18+, Vite, Tailwind CSS, Lucide Icons, Recharts (hourly/24h trends & exposure bars), Leaflet + OpenStreetMap (stations, routes, community hotspots) |
| **Backend API** | Python 3.14, FastAPI, Uvicorn, Pydantic v2, HTTPX / Requests, APScheduler |
| **Data & ML** | Pandas, NumPy, Scikit-learn, XGBoost, LightGBM, Joblib |
| **GenAI & RAG** | Google Gemini API (`google-genai`), LangChain / custom hybrid retriever, FAISS / ChromaDB, embedding model, structured JSON citations |
| **Database & Cache** | PostgreSQL + PostGIS (production) / SQLite + SQLAlchemy (zero-config local dev), Redis / `cachetools` TTL cache |
| **External APIs** | OpenAQ v3 REST API, CPCB / OGD India API, Open-Meteo Air Quality (CAMS) & Weather APIs, OpenStreetMap / Overpass API |
| **Optional IoT** | ESP32 + PMS5003/PMS7003 (PM) + SCD40 (CO₂, temp, RH) over HTTP/MQTT |
| **Testing & Eval** | Pytest, FastAPI `TestClient`, ML backtesting metrics, System A vs. System B benchmark harness |

### 5.2 Algorithms & Calculations Implemented

#### 1. Official CPCB National AQI (NAQI) Engine (`naqi.py`)
- Implements CPCB linear piecewise sub-index interpolation across all 6 Indian AQI categories (*Good 0–50, Satisfactory 51–100, Moderate 101–200, Poor 201–300, Very Poor 301–400, Severe 401–500*).
- Computes sub-indices for PM₂.₅, PM₁₀, NO₂, SO₂, CO (8h), O₃ (8h), and NH₃ using official breakpoints.
- Overall $\text{NAQI} = \max(\text{valid sub-indices})$ only when CPCB minimum-data validity conditions are met (e.g., at least 3 pollutants with at least one being PM₂.₅ or PM₁₀); otherwise returns individual pollutant readings and marks overall AQI as `Unavailable`.

#### 2. Outdoor PM₂.₅ Forecasting Pipeline (`train_forecaster.py` + `predictor.py`)
- **Models:** **XGBoost** / **LightGBM** regressors trained separately for horizons $h \in \{+1\text{h}, +6\text{h}, +24\text{h}\}$.
- **Engineered Features:**
  - Temporal: `hour` (cyclical sin/cos + raw), `day_of_week`, `month`, `is_winter` (Nov–Feb).
  - Autoregressive lags & rolling stats: `pm25_lag_1h`, `pm25_lag_3h`, `pm25_lag_6h`, `pm25_lag_24h`, `pm25_roll_mean_6h`, `pm25_roll_mean_24h`, `pm25_roll_std_6h`.
  - Meteorology: `temperature_2m`, `relative_humidity`, `wind_speed_10m`, `wind_direction_10m`, `surface_pressure`, `precipitation`, `cloud_cover`.
  - Spatial/Context: `city`, `station_id`, `distance_to_station`.
- **Evaluation:** Chronological 70/15/15 split evaluated on **MAE**, **RMSE**, and **NAQI-band accuracy** against a persistence baseline and CAMS forecast.

#### 3. Indoor Air Quality Estimator (`indoor_model.py` + `indoor_advisor.py`)
- **ML Path (when DALTON-trained model is active):** Random Forest / XGBoost predicting `indoor_PM25_next_hour` and `indoor_risk_category` from indoor pollutants, temperature, humidity, and activity state.
- **Physics Mass-Balance Fallback (no indoor sensor):** Single-zone box-model approximation combining outdoor PM₂.₅ infiltration ($P_{\text{infil}} \cdot C_{\text{out}}$ adjusted by window state and road proximity), indoor source generation ($S_{\text{cooking}} + S_{\text{incense}}$), and removal/decay (exhaust fan, cross-ventilation, purifier CADR). Always labeled as a *model-based estimate, not a physical measurement*.
- **Ventilation Window Algorithm:** Scans the next 24h outdoor PM₂.₅ curve vs. indoor source schedule to detect the lowest-pollution **safe ventilation windows** (e.g., mid-afternoon boundary-layer mixing) and warns against opening windows during morning/evening inversion peaks unless indoor cooking smoke requires immediate exhaust.

#### 4. Personal Exposure Estimation Engine (`exposure.py`)
- Computes deterministic relative daily exposure across time-blocks $i = 1 \dots n$:
  $$E_{\text{rel}} = \sum_{i=1}^{n} C_i \times t_i \times f_{\text{activity}, i} \times \left(1 - \eta_{\text{mask}, i}\right)$$
  where $C_i$ is environment-adjusted PM₂.₅ ($\mu\text{g/m}^3$), $t_i$ is duration (hours), $f_{\text{activity}, i}$ is inhalation/ventilation multiplier (rest = `1.0`, light commute/walk = `1.5`, vigorous outdoor exercise = `2.8`), and $\eta_{\text{mask}, i}$ is mask filtration efficiency (none = `0`, surgical = `0.35`, properly fitted N95 = `0.85`).
- Outputs an **hourly exposure-risk timeline**, identifies the top high-exposure activities, and compares **Baseline Schedule vs. Adjusted Schedule** ($\Delta E_{\text{rel}}\%$).

#### 5. Adaptive Daily Routine & Budget-Aware Recommender (`routine_planner.py` + `sustainability.py`)
- Evaluates multi-member household personas (e.g., *school-going children*, *commuting parent*, *WFH parent*, *elderly*) against hourly forecasts and household constraints.
- Assigns every feasible intervention a **Budget Tier** (`Free`, `Low-Cost`, `Higher Investment`), **Primary Goal Tag** (`Exposure Reduction`, `Emission Reduction`, or `Both`), and **Priority Score** based on expected impact and feasibility.

#### 6. Pollution-Aware Route Scorer (`route_scorer.py`)
- Evaluates candidate routes over OpenStreetMap road segments $j = 1 \dots m$:
  $$E_{\text{route}} = \sum_{j=1}^{m} C_j \times t_j, \qquad R = \alpha \cdot \tilde{T} + \beta \cdot \tilde{E}_{\text{route}}$$
- Supports three user modes: **Fastest** ($\alpha=1, \beta=0$), **Lower Exposure** ($\alpha=0.2, \beta=0.8$), and **Balanced** ($\alpha=0.5, \beta=0.5$), explaining *why* a slightly longer residential/metro corridor beats a congested arterial highway.

#### 7. Transparent Impact & Emissions Engine (`impact.py`)
- Tracks committed and completed actions, computing:
  - **Exposure Hours Avoided** & **Relative PM₂.₅ Exposure Change (%)** (only displayed once baseline & modified logs exist; otherwise `--`).
  - **Avoided $\text{CO}_2\text{e}$ & Tailpipe PM** using documented India-specific emission factors (e.g., IPCC / ARAI / CEA factors for petrol car vs. metro/bus/2-wheeler/walk, LPG/induction/appliance efficiency).
- Every metric includes an inspectable **"How this was calculated"** formula & assumption breakdown.

#### 8. Evidence-Grounded RAG + Gemini Assistant (`retriever.py` + `assistant.py`)
- **Pipeline:** User query + live city/station context + deterministic engine outputs → Hybrid vector/keyword retrieval (**FAISS / Chroma** over curated WHO/CPCB/CEEW/IPCC/research chunks) → **Gemini API** structured prompt enforcing *no fabricated numbers* → Response with:
  1. Current situation & direct answer
  2. Tailored household alternatives (budget-aware)
  3. Expected exposure/emission impact
  4. Explicit source citations (`[WHO 2024]`, `[CPCB NAQI]`, `[Thakur & Patel 2023]`)
  5. Confidence & data-limitation disclosure.
- **Offline / No-Key Fallback:** Deterministic evidence assembler that formats retrieved scientific chunks + live engine calculations into a structured grounded response if `GEMINI_API_KEY` is absent.

---

## 6. Expected Application Screens & User Journey

### 6.1 Seven Integrated Screens
1. **Air Quality Dashboard (Essential):** Live/Delayed/Forecast badges, nearest verified station & distance, CPCB NAQI + pollutant breakdown (PM₂.₅, PM₁₀, NO₂, SO₂, CO, O₃), weather & wind inversion context, 24-hour ML + CAMS forecast chart, city switcher (*Delhi, Mumbai, Pune, Bengaluru, Nashik*).
2. **Personalized Daily Routine (Essential):** Role-by-role daily timeline for each family member, optimal outdoor/exercise/ventilation windows, commute timing alerts, dynamic re-planning on pollution shifts.
3. **Indoor Air Quality Advisor (Essential):** Interactive household questionnaire (cooking fuel, exhaust, incense/agarbatti, road-facing windows, purifier availability), modeled indoor risk & source breakdown, smart window-opening schedule, free/DIY/purifier recommendations (plus optional ESP32 live sensor endpoint).
4. **Sustainable Alternatives (Essential):** Action catalog segmented into **Free**, **Low-Cost**, and **Higher Investment**, tagged clearly as *Reduces Your Exposure* vs. *Reduces Community Emissions*, with one-click "Commit to Action".
5. **Personal Impact Dashboard (Differentiator):** Shows `--` until actions are logged; once active, displays Baseline vs. Modified exposure comparison, hours of severe air avoided, estimated $\text{kg CO}_2\text{e}$ avoided, weekly streaks, and transparent formula cards.
6. **AI Clean Air Assistant (GenAI Core):** Conversational chat grounded in the family's profile, live local data, and RAG knowledge base, displaying source citations, confidence level, and suggested follow-ups.
7. **Community Air Quality Dashboard (Extended):** Neighbourhood observations (strictly separated from verified CPCB/OpenAQ station pins on the map), local hotspot reporting, school/college outdoor sports advisories, and housing-society clean-air challenges.

### 6.2 End-to-End Reference Scenario (Mumbai Family)
- **Profile:** 2 school-going children, 1 commuting parent, 1 WFH parent, LPG cooking, no air purifier, limited budget.
- **Generated Family Clean Air Action Plan:**
  - *Children:* Shift outdoor play/sports indoors or to the safest afternoon window when PM₂.₅ dips; check school advisory.
  - *Commuting Parent:* Switch 2–3 trips/week to metro/less congested corridor; avoid peak morning traffic stagnation.
  - *WFH Parent:* Run externally vented kitchen exhaust during LPG cooking, wet-mop instead of dry-sweeping, keep road-facing windows closed during peak hours, ventilate during clean-air window.
  - *Impact Tracker:* Remains `--` until actions are committed/completed, then transparently calculates baseline vs. modified exposure and avoided $\text{CO}_2\text{e}$.

---

## 7. Phased Implementation Roadmap

| Phase | Scope & Deliverables | Key Verification / Exit Criteria |
| :--- | :--- | :--- |
| **Phase 0: Project Setup & Survey Schema** | Repo structure (`backend/`, `frontend/`, `data/`), `.env.example`, PostgreSQL/SQLite schema, 30–50 participant household survey JSON/CSV template. | Local FastAPI & Vite servers boot cleanly; DB migrations verified. |
| **Phase 1: Data Ingestion, Validation & CPCB NAQI** | `openaq_client.py`, `open_meteo_client.py`, `cpcb_ogd_client.py`, `validator.py` (3-tier fallback + freshness badges), official `naqi.py`, unit tests. | Live fetch works for all 5 cities; missing values never zero-filled; CPCB breakpoints pass official test vectors. |
| **Phase 2: Deterministic Decision & Impact Engines** | `exposure.py`, `indoor_advisor.py`, `routine_planner.py`, `sustainability.py`, `impact.py`, `route_scorer.py`, and central **Daily Clean Air Action Plan** API. | Different household profiles produce distinct, budget-aware, scientifically valid action plans; impact metrics stay `--` until logged. |
| **Phase 3: ML Forecasting & Indoor Estimation** | Historical ingestion scripts (xKDR/OpenAQ + Open-Meteo/ERA5 + DALTON schema), feature engineering (`features.py`), XGBoost/LightGBM +1h/+6h/+24h trainer, indoor estimator + physics fallback. | Chronological 70/15/15 backtest reports MAE/RMSE vs. persistence baseline; inference API returns +1h/+6h/+24h forecasts. |
| **Phase 4: Grounded RAG & Gemini Assistant** | Curated WHO/CPCB/CEEW/IPCC/research corpus (`knowledge_base/`), FAISS/Chroma retriever, Gemini integration + offline grounded fallback, citation & confidence formatter. | Chat answers reference live profile + readings and return verifiable source citations without inventing numbers. |
| **Phase 5: React + Tailwind 7-Screen Frontend** | Interactive UI for all 7 screens, household onboarding wizard, live map & 24h charts, action-commitment flow, mobile-responsive layout. | Full end-to-end Mumbai & Delhi family user journeys verified against live backend. |
| **Phase 6: Evaluation & Validation** | Comparative benchmark (**System A: Generic AQI** vs. **System B: Personalized Assistant**) across 30–50 household scenarios, citation accuracy audit, documentation. | Quantified improvement in relevance, affordability, exposure-vs-emission clarity, and explainability. |

---

## 8. Evaluation Metrics & Verification Plan

| Evaluation Area | How We Measure Success |
| :--- | :--- |
| **ML Forecasting Accuracy** | MAE, RMSE, and CPCB AQI-band classification accuracy at +1h, +6h, +24h vs. persistence baseline (chronological test split). |
| **Exposure & Impact Accuracy** | Unit-tested deterministic checks against documented EPA/IPCC/CEA emission factors and reference exposure math. |
| **Indoor Guidance Validity** | Scenario test suite verifying cooking + no exhaust + high outdoor PM₂.₅ never gives naive "open all windows" advice. |
| **Evidence Grounding (RAG)** | % of AI chat recommendations backed by retrieved WHO/CPCB/research citations; zero uncited numeric claims. |
| **Personalization A/B Benchmark** | Blind comparison of **System A (Generic AQI)** vs. **System B (Our Assistant)** on 30–50 household profiles scored on relevance, practicality, affordability, and reasoning clarity. |
| **Data Reliability & WP12 Integrity** | Freshness badge accuracy, graceful handling of stale/offline stations via 3-tier fallback, zero-imputation checks, strict 24h (PM/NO₂/SO₂) & 8h (CO/O₃) CPCB averaging-window gating, unverified-unit rejection, partial-year (`YTD`) & partial-month (`Dec 1–4`) cutoff disclosure, unrounded PM₂.₅ YoY %, and separation of selected location vs. physical station coordinates. |
