# 🌬️ VayuMitra — Urban Air Quality Assistant

[![Live App](https://img.shields.io/badge/Live%20Demo-Azure%20HTTPS-0ea5e9?style=for-the-badge)](https://20-193-248-182.sslip.io)
[![API Health](https://img.shields.io/badge/API%20Health-Live%20OK-10b981?style=for-the-badge)](https://20-193-248-182.sslip.io/api/health)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.12-009688?style=for-the-badge)](https://20-193-248-182.sslip.io/api/ml/metrics)

> **🌐 Live Deployed App:** **https://20-193-248-182.sslip.io**  
> **🩺 Live API Health:** **https://20-193-248-182.sslip.io/api/health**  
> **📊 Live ML Benchmarks:** **https://20-193-248-182.sslip.io/api/ml/metrics**  
> Deployed on **Microsoft Azure (`Standard_B2als_v2`, Central India, Ubuntu 24.04)** using **Docker Compose (`FastAPI + Nginx`)** behind **Caddy automatic Let's Encrypt HTTPS**.

**From AQI Awareness to Personal Air Quality Action Intelligence** — a full-stack, location-aware, GenAI decision-support platform that translates real-time outdoor air quality, meteorology, and household profiles into actionable daily schedules, physics-grounded indoor air interventions, sustainable lifestyle choices, and quantified environmental/exposure impact.

---

## 📖 Table of Contents
- [🌐 Live Deployment](#-live-deployment)
- [📌 Project Overview](#-project-overview)
- [✨ Key Features](#-key-features)
- [🏗️ System Architecture](#️-system-architecture)
- [📊 ML Forecasting Benchmarks (`v2.0.0`)](#-ml-forecasting-benchmarks-v200)
- [🛠️ Technology Stack](#️-technology-stack)
- [🗄️ Database Schema & Inspection](#️-database-schema--inspection)
- [📂 Project Structure](#-project-structure)
- [⚙️ Setup & Deployment Instructions](#️-setup--deployment-instructions)
- [🔐 Google Sign-In Setup (`GOOGLE_CLIENT_ID`)](#-google-sign-in-setup-google_client_id)
- [🌐 API Endpoint Reference (`28` Routes)](#-api-endpoint-reference-28-routes)
- [🧪 Testing & Verification](#-testing--verification)
- [⚠️ Scientific Scope & Honest Boundaries](#️-scientific-scope--honest-boundaries)
- [📚 Additional Documentation](#-additional-documentation)

---

## 🌐 Live Deployment

| Resource | URL / Details |
| :--- | :--- |
| **Live Web App (HTTPS)** | **https://20-193-248-182.sslip.io** |
| **Health Endpoint** | **https://20-193-248-182.sslip.io/api/health** |
| **ML Metrics Endpoint** | **https://20-193-248-182.sslip.io/api/ml/metrics** |
| **Cloud Host** | Microsoft Azure (`Standard_B2als_v2`, 2 vCPU, 4 GiB RAM, Central India) |
| **TLS & Reverse Proxy** | Caddy `2.6.2` (Let's Encrypt auto-HTTPS) → Nginx `1.27-alpine` → FastAPI + Uvicorn |
| **Runtime Cache & DB** | `l1_memory+l2_redis` cache + SQLite WAL persistent volume (`data/urban_aq.db`) |

---

## 📌 Project Overview

Standard AQI dashboards tell families *"Today's AQI is 350 — wear an N95 mask"*, leaving critical daily decisions unanswered:
- **When** is the safest time window to commute or open windows for ventilation?
- **How much** does LPG vs. biomass cooking, exhaust fans, incense/mosquito coils, or HEPA filtration change indoor PM2.5?
- **Which actions** actually cut personal exposure vs. $\text{CO}_2\text{e}$ emissions within a household's budget tier?

**VayuMitra** addresses these gaps by combining live multi-provider Indian air quality aggregation, causal XGBoost PM2.5 forecasting (`+1h`, `+6h`, `+24h`), an analytical single-zone indoor mass-balance ODE model, multi-user authentication (Argon2id + Google Sign-In), SQLite WAL persistence, and a source-grounded TF-IDF RAG assistant powered by Google Gemini (with deterministic offline fallback).

---

## ✨ Key Features

- **Official CPCB NAQI & 3-Tier Live Cascade:**
  - Pools **CPCB / OGD India**, **OpenAQ v3** (per-sensor 6h freshness gate, `ppb` → `µg/m³` conversion, 24h rolling PM mean), **WAQI** (including EPA gaseous `iaqi` inversion), and **Open-Meteo (CAMS + ERA5)**.
  - Enforces explicit `Live`, `Delayed`, `Forecast`, and `Unavailable` freshness badges and **never zero-fills** missing sensor readings.
- **ML PM2.5 Forecasting (`+1h` / `+6h` / `+24h`):**
  - Trained `v2.0.0` `XGBRegressor` delta models on `28` causal features (`backend/app/ml/features.py`) using `xgboost-cpu==3.4.1`, with transparent identity tracking (`XGBoost` vs. `anchored_cams_meteorology_baseline` fallback).
- **Analytical Indoor Air Quality Physics Advisor:**
  - Single-zone mass-balance ODE model ($dC_{\text{in}}/dt = P\lambda C_{\text{out}} + S/V - (\lambda + k_{\text{dep}} + k_{\text{filter}})C_{\text{in}}$) accounting for cooking fuel, kitchen exhaust, incense/coils, road proximity, rated purifier CADR, and budget tiers (*Free / Low-Cost / Higher Investment*), clearly separating measured IoT sensor readings from modeled 1h scenario predictions.
- **Personal Exposure, Route Comparison & Routine Planner:**
  - Multi-member household schedule optimizer computing relative exposure ($E_{\text{rel}} = \sum C_i \cdot t_i \cdot f_{\text{activity}} \cdot (1 - \eta_{\text{mask}})$) and strict provenance-gated route comparisons.
- **Multi-User Authentication & Google Sign-In:**
  - First-party **Argon2id** password hashing (`argon2-cffi`), **Google Identity Services** ID token verification (`POST /api/auth/google` via `google.oauth2.id_token`), SHA-256 hashed server session tokens in `HttpOnly` cookies, session-bound `X-CSRF-Token` validation, and strict per-user profile/impact ownership isolation.
- **Transparent Impact Tracker & Community Reports:**
  - Starts blank (`--`) until user-logged actions exist and tracks avoided $\text{CO}_2\text{e}$ (`kg/week` using ARAI/CEA/IPCC factors) alongside mitigated exposure-hours, plus city-level community hotspot reporting.
- **Evidence-Grounded RAG Assistant:**
  - TF-IDF cosine + keyword topic boost retriever over `10` curated WHO (2024), CPCB, CEEW, Thakur & Patel (2023), and IPCC documents with user/location/IoT-scoped response caching and deterministic fallback when Gemini is unavailable.
- **Hierarchical India Location Picker & Map:**
  - Interactive Leaflet + OpenStreetMap/Google tile map with 6-digit India Post pincode lookup, 6-level cascading India selector (`Country → State → District → Taluka → Area → Pincode`), GPS auto-detection, and Nominatim search.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    Browser["User Browser - React 19 + Vite SPA"] -->|"Port 443 HTTPS (Production)"| Caddy["Caddy TLS Proxy - Let's Encrypt"]
    Caddy -->|"127.0.0.1:8080"| Nginx["web Container - nginx:1.27-alpine"]
    Browser -->|"Port 80 HTTP (Local Docker)"| Nginx

    subgraph DockerNet["Docker Compose Network"]
        Nginx -->|"Static SPA / and /assets/"| StaticSPA["React Bundle /usr/share/nginx/html"]
        Nginx -->|"Reverse Proxy /api/* (20r/s burst 30)"| Backend["backend Container - FastAPI + Uvicorn :8000"]
    end

    Backend -->|"SQLAlchemy ORM + WAL"| SQLite["Persistent Volume ./data/urban_aq.db"]
    Backend -->|"Read-Only Joblib + Metrics"| ML["Volume ./ml_artifacts:ro - XGBoost CPU 3.4.1"]
    Backend -->|"L1 TTLCache + L2 Redis"| Redis["Redis Cache"]
    Backend -->|"Live AQI + Weather + Geocode"| APIs["CPCB OGD · OpenAQ v3 · WAQI · Open-Meteo · India Post"]
    Backend -->|"Verified ID Tokens + Grounded Chat"| Google["Google OAuth2 + Gemini API"]
```

---

## 📊 ML Forecasting Benchmarks (`v2.0.0`)

All numbers below match [`ml_artifacts/forecaster_metrics.json`](ml_artifacts/forecaster_metrics.json) verbatim:
- **Dataset & Provenance:** `177,240` usable hourly rows (`25,320` per city; `177,576` raw minus `336` lag-window edge NaNs) spanning `2024-01-02 00:00:00` to `2026-11-21 23:00:00` IST across 7 Indian cities (`delhi`, `mumbai`, `pune`, `bengaluru`, `nashik`, `thane`, `vasind`), built from Open-Meteo CAMS Air Quality Archive (`pm2_5`) and ERA5 Meteorological Reanalysis grids (`28` causal features).
- **Split:** `70%` Train (`124,067`) / `15%` Validation (`26,587`) / `15%` Chronological Held-Out Test (`26,586`) + 7-City Leave-One-City-Out (`LOCO`).

### Chronological Held-Out Test Set (`n = 26,586`, Delta Formulation)

| Horizon | Selected Model | MAE (`ug/m3`) | RMSE (`ug/m3`) | $R^2$ | NAQI Band Accuracy | Persistence MAE |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **+1h** | **XGBoost (delta)** | **1.58** | **3.52** | **0.987** | **96.2%** | 2.26 |
| **+6h** | **XGBoost (delta)** | **6.14** | **11.12** | **0.874** | **85.0%** | 8.60 |
| **+24h** | **XGBoost (delta)** | **7.89** | **14.30** | **0.794** | **80.8%** | 8.50 |

<details>
<summary>Full baseline comparison (Persistence, LinearRegression, RandomForest, XGBoost) &amp; 7-city LOCO results</summary>

#### Baseline Comparison on Chronological Test Set (`n = 26,586`)

| Horizon | Persistence MAE / RMSE / $R^2$ / Acc | LinearRegression MAE / RMSE / $R^2$ / Acc | RandomForest MAE / RMSE / $R^2$ / Acc | XGBoost MAE / RMSE / $R^2$ / Acc |
| :--- | :---: | :---: | :---: | :---: |
| **+1h** | 2.26 / 4.60 / 0.978 / 94.3% | 1.91 / 4.00 / 0.984 / 95.5% | 1.60 / 3.58 / 0.987 / 96.2% | **1.58 / 3.52 / 0.987 / 96.2%** |
| **+6h** | 8.60 / 15.68 / 0.750 / 80.1% | 7.19 / 12.46 / 0.842 / 83.4% | 6.63 / 11.60 / 0.863 / 84.0% | **6.14 / 11.12 / 0.874 / 85.0%** |
| **+24h** | 8.50 / 15.92 / 0.745 / 79.9% | 8.49 / 15.07 / 0.771 / 80.3% | 8.00 / 14.55 / 0.786 / 80.5% | **7.89 / 14.30 / 0.794 / 80.8%** |

#### 7-City Leave-One-City-Out (LOCO) Mean Performance (`25,320` rows/city)

| Horizon | Mean LOCO MAE (`ug/m3`) | Mean LOCO RMSE (`ug/m3`) | Mean LOCO $R^2$ | Mean Persistence MAE | Beats Persistence |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **+1h** | **1.83** | **3.29** | **0.980** | 2.52 | Yes |
| **+6h** | **7.81** | **11.68** | **0.758** | 9.89 | Yes |
| **+24h** | 9.60 | 14.10 | 0.650 | **9.55** | No (see note) |

- **24h LOCO Note:** Mean `+24h` LOCO MAE (`9.60`) trails persistence (`9.55`) only when extreme Delhi winter smog (`25.31` vs `22.25`) is held out from training; all six other unseen cities (`mumbai` `7.51` vs `8.33`, `pune` `6.89` vs `7.33`, `bengaluru` `6.26` vs `6.60`, `nashik` `6.44` vs `6.77`, `thane` `7.49` vs `8.33`, `vasind` `7.27` vs `7.26`) improve upon or match persistence.

</details>

### Regenerating the Training Dataset & Artifacts
`data/processed/` is gitignored because `outdoor_7cities_multiyear_hourly.csv` (~9.3 MB) is reproducible from Open-Meteo's public CAMS & ERA5 APIs:
```powershell
cd backend
python -m app.ml.train_forecaster
```
To force a fresh API re-download when a cached CSV already exists locally:
```powershell
python -c "from app.ml.train_forecaster import train_and_save; train_and_save(use_cached_csv=False)"
```

---

## 🛠️ Technology Stack

### **Frontend**
- **React 19** & **Vite 6**: Component UI and fast production bundling
- **Tailwind CSS v4**: Utility-first responsive dark UI
- **Leaflet & React-Leaflet**: Interactive pollution station & corridor maps
- **Recharts**: 24h/7d/30d history, 48h CAMS curve, and 2023–2026 YTD trend visualizations
- **Google Identity Services (GIS)**: Dynamic client-side Google Sign-In widget

### **Backend & AI/ML**
- **Python 3.12** & **FastAPI + Uvicorn**: Async API server with middleware rate limiting & security headers
- **XGBoost (`xgboost-cpu==3.4.1`)**, **scikit-learn**, **pandas**, **numpy**, **scipy**, **joblib**: Causal forecasting & TF-IDF RAG retrieval
- **Google Gemini SDK (`google-genai`)** & **Google Auth (`google-auth`)**: Grounded LLM chat & ID-token verification

### **Database, Caching & DevOps**
- **SQLite (WAL mode)** via **SQLAlchemy**: Zero-config persistent storage (`data/urban_aq.db`) with PostgreSQL URL support
- **cachetools (L1)** + **Redis (optional L2)**: Async multi-tier response caching
- **argon2-cffi**: Memory-hard Argon2id password hashing + SHA-256 session tokens + CSRF protection
- **Docker & Docker Compose + Nginx (`1.27-alpine`)**: Production multi-container runtime

---

## 🗄️ Database Schema & Inspection

`data/urban_aq.db` runs in `WAL` mode (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`) across **8 tables**:
`users`, `sessions`, `auth_rate_limits`, `household_profiles`, `action_logs`, `community_reports`, `iot_indoor_readings`, and `historical_observations`.

### Quick Stepwise Inspection
* **VS Code / Antigravity GUI:** Install the **SQLite Viewer** extension (`Ctrl+Shift+X`) and open [`data/urban_aq.db`](data/urban_aq.db) directly from the Explorer sidebar.
* **Docker CLI (no extra install required):**
  ```powershell
  # List tables and row counts
  docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print([(r[1], c.execute(f'SELECT COUNT(*) FROM {r[1]}').fetchone()[0]) for r in c.execute('PRAGMA table_list').fetchall() if r[0]=='main' and not r[1].startswith('sqlite_')])"

  # Inspect users table
  docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print('\n'.join(str(r) for r in c.execute('SELECT id, email, display_name, auth_provider, created_at FROM users').fetchall()))"
  ```

---

## 📂 Project Structure

```text
Urban-Air-Quality-Assistant/
├── .env.example                            # Environment variable template (API keys, auth, Google Sign-In)
├── .dockerignore                           # Excludes .env, .venv, tests, local wheels, DBs from Docker context
├── docker-compose.yml                      # Multi-container backend (:8000) + Nginx web (:80) orchestration
├── Dockerfile                              # Single-container build (Node SPA + FastAPI, SERVE_SPA_STATIC=true)
├── render.yaml                             # Single-container PaaS deployment blueprint
├── API_AND_DATA_FETCH_ARCHITECTURE.md      # API data pipelines, cadence, GPS/city resolution & production validator
├── PROJECT_PLAN.md                         # Problem statement, datasets & research methodology
├── PROJECT_TECHNICAL_HANDOFF.md            # Evidence-based codebase audit & reviewer handoff
├── DOCKER_AND_KALI_IMPLEMENTATION_GUIDE.md # Detailed Mermaid diagrams, Docker, SQLite & WSL2 Kali guide
├── backend/
│   ├── Dockerfile                          # python:3.12-slim + libgomp1 + xgboost-cpu + non-root appuser
│   ├── requirements.txt                    # Production dependencies (16 packages, excludes pytest)
│   ├── requirements-dev.txt                # Development dependencies (+ pytest)
│   ├── app/
│   │   ├── main.py                         # FastAPI entrypoint, security middleware & 28 HTTP endpoints
│   │   ├── auth.py                         # Argon2id, SHA-256 sessions, CSRF & Google ID token verification
│   │   ├── config.py                       # 7 preset CityConfigs & Pydantic Settings
│   │   ├── schemas.py                      # Pydantic v2 request/response contracts
│   │   ├── cache.py / rate_limit.py        # L1/L2 Redis cache, cooldown reconnect & IP rate limiter
│   │   ├── circuit_breaker.py / http_pool.py
│   │   ├── location_hierarchy.py           # India hierarchy + India Post pincode & Nominatim lookup
│   │   ├── data_providers/                 # aggregator, openaq, cpcb_ogd, waqi, open_meteo, validator
│   │   ├── db/database.py                  # SQLAlchemy 8-table schema, WAL mode & additive migrations
│   │   ├── engines/                        # naqi, indoor_advisor, exposure, routine_planner, route_scorer, impact, sustainability
│   │   ├── ml/                             # features, predictor, train_forecaster, indoor_model
│   │   └── rag/                            # assistant, retriever, knowledge_base/scientific_corpus.json
│   └── tests/                              # Pytest suites (auth, ML, data integrity, routes, DB)
├── frontend/
│   ├── Dockerfile                          # Multi-stage node:22-alpine build -> nginx:1.27-alpine
│   └── src/
│       ├── App.jsx / api.js                # Root SPA shell & CSRF-aware API client
│       ├── context/AuthContext.jsx         # Auth & Google Sign-In state provider
│       ├── components/                     # Dashboard, Indoor, Routine, Sustainable, Impact, Weather, Chat, Community, AuthPanel, LocationPicker, AirQualityMap
│       └── utils/                          # Helper modules + Node test suites
├── ml_artifacts/                           # Pre-trained pm25_forecaster.joblib & forecaster_metrics.json
└── nginx/nginx.conf                        # Reverse proxy (/api/ -> backend:8000) & SPA fallback
```

---

## ⚙️ Setup & Deployment Instructions

### Option 1 — Docker Compose (Recommended Production-Like Run)
1. **Configure `.env`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill in your API keys (`GEMINI_API_KEY`, `OPENAQ_API_KEY`, `WAQI_API_KEY`, `DATA_GOV_IN_API_KEY`, and optional `GOOGLE_CLIENT_ID`). Keep `SESSION_COOKIE_SECURE=false` for local HTTP `http://localhost` testing (`true` on HTTPS production).
2. **Build and Start Containers:**
   ```powershell
   docker compose up -d --build --wait
   ```
   > If BuildKit hits an `x509` Hub metadata error behind a proxy, run `docker buildx use default`, pull base images first (`docker pull python:3.12-slim`, `docker pull node:22-alpine`, `docker pull nginx:1.27-alpine`), then rerun `docker compose up -d --build --wait`.
3. **Open the App:**
   - Web UI: `http://localhost`
   - Backend health JSON: `http://localhost/api/health`

### Option 2 — Local Development (Backend + Frontend)
1. **Install & Run Backend:**
   ```powershell
   pip install -r backend/requirements-dev.txt
   uvicorn app.main:app --app-dir backend --reload --port 8000
   ```
2. **Install & Run Frontend:**
   ```powershell
   npm --prefix frontend ci
   npm --prefix frontend run dev
   ```
   Open `http://localhost:5173`.

### Option 3 — Cloud VM Deployment (Azure / Ubuntu + Caddy HTTPS)
The live deployment at **https://20-193-248-182.sslip.io** runs this stack on an Ubuntu 24.04 Azure VM (`Standard_B2als_v2`):
1. Install Docker (`docker.io`, `docker-compose-v2`) and `caddy`, then clone the repository and copy `.env`, `ml_artifacts/`, and `data/urban_aq.db`.
2. In `.env`, configure production HTTPS variables:
   - `APP_ENV=production`
   - `SESSION_COOKIE_SECURE=true`
   - `FRONTEND_ORIGIN=https://<your-domain-or-sslip-host>`
   - `ALLOWED_FRONTEND_ORIGINS=https://<your-domain-or-sslip-host>`
   - `ALLOWED_HOSTS=<your-domain-or-sslip-host>,<vm-ip>,localhost,127.0.0.1`
3. Bind `web` to `127.0.0.1:8080:80` via `docker-compose.override.yml`, reverse-proxy `127.0.0.1:8080` through `/etc/caddy/Caddyfile` for automatic Let's Encrypt TLS, and launch with `docker compose up -d --build --wait`.

### Option 4 — Single-Container PaaS (`Dockerfile` / `render.yaml`)
For single-container cloud hosts (e.g., Render / Railway), use the root [`Dockerfile`](Dockerfile) (`SERVE_SPA_STATIC=true`, `PORT=8000`) or [`render.yaml`](render.yaml).

---

## 🔐 Google Sign-In Setup (`GOOGLE_CLIENT_ID`)

1. Open [Google Cloud Console](https://console.cloud.google.com/) → **APIs & Services → Credentials → Create Credentials → OAuth client ID** (**Web application**).
2. Add `http://localhost` (Docker), `http://localhost:5173` (Vite dev), and your HTTPS production origin (e.g., `https://20-193-248-182.sslip.io`) under **Authorized JavaScript origins**.
3. Add `GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com` to `.env`.
4. Reload the backend container (no image rebuild required):
   ```powershell
   docker compose up -d --no-build --force-recreate backend
   ```

---

## 🌐 API Endpoint Reference (`28` Routes)

| Domain | Endpoints | Auth / Access |
| :--- | :--- | :--- |
| **Authentication** | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/google/config`, `POST /api/auth/google`, `POST /api/auth/logout`, `GET /api/auth/me` | Public auth + 15m rate limit; `logout` requires Cookie + `X-CSRF-Token` |
| **Health & ML Metrics** | `GET /api/health`, `GET /api/ml/metrics`, `GET /api/cities` | Public |
| **Locations** | `GET /api/locations/hierarchy`, `GET /api/locations/pincode/{pincode}`, `GET /api/locations/resolve`, `GET /api/geocode` | Public |
| **Air Quality** | `GET /api/air-quality/{city_id}`, `GET /api/air-quality/coords`, `GET /api/air-quality/history`, `GET /api/air-quality/monthly-trends` | Public (per-IP rate limit) |
| **Profiles & Impact** | `GET /api/profile/{profile_id}`, `PUT /api/profile/{profile_id}`, `GET /api/impact/{profile_id}`, `POST /api/impact/log`, `DELETE /api/impact/{profile_id}` | Authenticated Cookie + Owner (`+ X-CSRF-Token` on mutations) |
| **Planning, Chat & Routes** | `POST /api/action-plan`, `POST /api/routes/compare`, `POST /api/chat` | Public / session-aware (`_resolve_aq` + rate limit) |
| **Community & IoT** | `GET /api/community/{city_id}`, `POST /api/community`, `POST /api/iot/indoor` | `POST /api/community`: Cookie + CSRF; `POST /api/iot/indoor`: `ENABLE_IOT_INGESTION` + token or owner |

---

## 🧪 Testing & Verification

```powershell
# Backend test suite
cd backend
python -m pytest -q tests/

# Frontend unit tests & production bundle check
cd ..\frontend
node --test src/utils/*.test.js
npm run build
```

Verified on `2026-12-15`:
- **Backend `pytest`:** `92 passed, 5 warnings in 45.67s` (0 failed, 0 skipped).
- **Frontend Node unit tests (`src/utils/*.test.js`):** `18 passed, 0 failed, 0 skipped`.
- **Frontend `vite build` (in Docker):** `2055 modules transformed`, clean production bundle.
- **Live Cloud Deployment (`https://20-193-248-182.sslip.io`):** `backend` (`:8000`) and `web` (`127.0.0.1:8080`) containers healthy behind Caddy Let's Encrypt HTTPS, `/api/health` returning `status: ok` (`l1_memory+l2_redis`), and `v2.0.0 XGBoost` inference verified live on `/api/air-quality/vasind` and `/api/ml/metrics`.

---

## ⚠️ Scientific Scope & Honest Boundaries

- **Outdoor Forecaster:** Trained and evaluated on smooth **Open-Meteo CAMS / ERA5 reanalysis** grids, not noisy street-level CPCB stations; extreme out-of-distribution Delhi winter smog at `+24h` LOCO trails persistence (`9.60` vs `9.55` mean MAE).
- **Indoor Estimator:** Analytical mass-balance ODE conservation is exact, while residential default parameters (`V = 120 m³`, `k_dep = 0.40 h⁻¹`, penetration/source terms) remain scenario estimates (`±30%`) until calibrated against paired physical home sensor telemetry.
- **Road-Network Routing:** Explicit routing providers (`OSRM` / `OpenRouteService`) remain gated unless configured via `ROUTING_PROVIDER` in `.env`.

---

## 📚 Additional Documentation

- [`API_AND_DATA_FETCH_ARCHITECTURE.md`](API_AND_DATA_FETCH_ARCHITECTURE.md) — API ingestion pipeline, cadence, fallback behavior, GPS/city resolution, and production config rules.
- [`PROJECT_PLAN.md`](PROJECT_PLAN.md) — Problem decomposition, dataset strategy, and evaluation plan.
- [`PROJECT_TECHNICAL_HANDOFF.md`](PROJECT_TECHNICAL_HANDOFF.md) — Full architectural, mathematical, and reviewer audit report.
- [`DOCKER_AND_KALI_IMPLEMENTATION_GUIDE.md`](DOCKER_AND_KALI_IMPLEMENTATION_GUIDE.md) — Detailed Mermaid architecture, auth sequence, ER diagrams, SQLite queries, and Kali WSL2 reference.
