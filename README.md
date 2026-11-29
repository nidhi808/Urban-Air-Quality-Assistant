# Urban Air Quality Assistant (`VayuMitra`)

**From AQI Awareness to Personal Air Quality Action Intelligence** — a location-aware, lifestyle-aware GenAI decision-support platform that translates outdoor air quality, weather, and indoor household profiles into practical daily routines, affordable indoor hacks, and measurable impact.

See [`PROJECT_PLAN.md`](PROJECT_PLAN.md) for the complete problem analysis, research gap matrix, dataset strategy, algorithms, and evaluation methodology.

## Key Capabilities
- **Official CPCB NAQI & 3-Level Fallback:** Integrates CPCB/OGD India, OpenAQ v3, WAQI, and Open-Meteo (CAMS + meteorology) with explicit `Live`, `Delayed`, `Forecast`, and `Unavailable` freshness badges and never zero-fills missing readings.
- **ML PM2.5 Forecasting (+1h / +6h / +24h):** Pre-trained XGBoost (`v2.0.0 XGBoost`) causal forecasting artifacts (`ml_artifacts/`) with CAMS-anchored meteorology fallback (`anchored_cams_meteorology_baseline`) when artifacts or history are unavailable.
- **Smart Indoor Air Quality Advisor:** Single-zone mass-balance ODE model accounting for LPG/biomass cooking, kitchen exhaust, incense/coils, road proximity, and budget tiers (*Free / Low-Cost / Higher Investment*), plus optional token-authenticated ESP32 IoT ingestion (`/api/iot/indoor`).
- **Personal Exposure & Routine Planner:** Computes deterministic $E_{\text{rel}} = \sum C_i \cdot t_i \cdot f_{\text{activity}} \cdot (1 - \eta_{\text{mask}})$ across family roles and enforces strict geometry + pollution provenance in route assessment.
- **First-Party Authentication & Transparent Impact Tracker:** Argon2id password hashing (`argon2-cffi`), SHA-256 hashed `HttpOnly` cookie sessions, session-bound `X-CSRF-Token` validation, and ARAI/CEA/IPCC $\text{CO}_2\text{e}$ tracking from user-entered inputs.
- **Evidence-Grounded Gemini RAG Assistant:** TF-IDF retrieval over curated WHO (2024), CPCB, Thakur & Patel (2023), CEEW, and IPCC documents with relevance thresholding, citation verification, deterministic fallback, and user-isolated caching.

## Quick Start

### 1. Configure `.env`
Copy `.env.example` to `.env` and set required secrets (`GEMINI_API_KEY`, API keys, and production `ALLOWED_FRONTEND_ORIGINS` / `ALLOWED_HOSTS`). Never commit `.env`.

### 2. Run Backend (FastAPI, Local Development)
```powershell
pip install -r backend/requirements-dev.txt
uvicorn app.main:app --app-dir backend --reload --port 8000
```

### 3. Run Backend Tests
```powershell
cd backend
pytest -v tests/
```

### 4. Run Frontend (React + Vite + Tailwind)
```powershell
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend run dev
```

### 5. Docker Compose Deployment (Linux Containers)
- Backend container (`backend/Dockerfile`) uses `python:3.12-slim`, installs `libgomp1` for XGBoost/scikit-learn, runs as non-root `appuser`, installs runtime dependencies from `backend/requirements.txt` (excluding `pytest`), persists SQLite in `./data:/app/data`, mounts `./ml_artifacts:/app/ml_artifacts:ro`, and defaults `UVICORN_WORKERS=1` for SQLite safety.
- Web container (`frontend/Dockerfile`) builds the Vite SPA with relative `/api/*` paths and serves it behind Nginx (`nginx/nginx.conf`).
- **Important HTTPS vs. Local HTTP Cookie Note:** In production over HTTPS, set `APP_ENV=production` and `SESSION_COOKIE_SECURE=true`. When testing `docker compose` locally over plain `http://localhost`, keep `SESSION_COOKIE_SECURE=false` so browsers accept the `HttpOnly` session cookie.
```bash
cp .env.example .env
docker compose up --build -d
```

## ML Forecasting Benchmark Results (`v2.0.0`)

All reported metrics below match [`ml_artifacts/forecaster_metrics.json`](ml_artifacts/forecaster_metrics.json) directly:
- **Dataset & Provenance:** `177,240` usable hourly rows (`25,320` per city; `177,576` raw rows minus `336` edge NaN rows) spanning `2024-01-02 00:00:00` to `2026-11-21 23:00:00` IST across 7 Indian cities (`delhi`, `mumbai`, `pune`, `bengaluru`, `nashik`, `thane`, `vasind`), built from Open-Meteo CAMS Air Quality Archive (`pm2_5`) and ERA5 Meteorological Reanalysis grids (`28` causal features; modeled grid archive, not physical CPCB station sensors).
- **Split:** `70%` Train (`124,067`) / `15%` Validation (`26,587`) / `15%` Chronological Test (`26,586`) + 7-City Leave-One-City-Out (`LOCO`).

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

`data/processed/` is gitignored because the multi-city hourly CSV (`outdoor_7cities_multiyear_hourly.csv`, ~9.3 MB) is reproducible from Open-Meteo's public CAMS Air Quality Archive and ERA5 Historical Weather APIs:

```powershell
cd backend
python -m app.ml.train_forecaster
```

- When `data/processed/outdoor_7cities_multiyear_hourly.csv` is not present on disk, [`train_and_save()`](backend/app/ml/train_forecaster.py) calls `fetch_city_history()` for all 7 configured cities from `2024-01-01` through `UTC today - 4 days`, caches the combined dataset at `data/processed/outdoor_7cities_multiyear_hourly.csv`, trains and validates the `+1h`, `+6h`, and `+24h` models, and writes `ml_artifacts/pm25_forecaster.joblib` and `ml_artifacts/forecaster_metrics.json`.
- To force a fresh API re-download when a cached CSV already exists locally, run:
```powershell
python -c "from app.ml.train_forecaster import train_and_save; train_and_save(use_cached_csv=False)"
```
