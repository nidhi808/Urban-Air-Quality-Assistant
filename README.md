# Urban Air Quality Assistant (`VayuMitra`)

**From AQI Awareness to Personal Air Quality Action Intelligence** — a location-aware, lifestyle-aware GenAI decision-support platform that translates outdoor air quality, weather, and indoor household profiles into practical daily routines, affordable indoor hacks, and measurable impact.

See [`PROJECT_PLAN.md`](PROJECT_PLAN.md) for the complete problem analysis, research gap matrix, dataset strategy, algorithms, and evaluation methodology.

## Key Capabilities
- **Official CPCB NAQI & 3-Level Fallback:** Integrates CPCB/OGD India, OpenAQ v3, WAQI, and Open-Meteo (CAMS + meteorology) with explicit `Live`, `Delayed`, `Forecast`, and `Unavailable` freshness badges and never zero-fills missing readings.
- **ML PM2.5 Forecasting (+1h / +6h / +24h):** Chronological `70/15/15` HistGradientBoosting pipeline (`backend/app/ml/train_forecaster.py`) with meteorology-adjusted autoregressive baseline fallback.
- **Smart Indoor Air Quality Advisor:** Accounts for LPG/biomass cooking, kitchen exhaust, incense/coils, road proximity, and budget tiers (*Free / Low-Cost / Higher Investment*), plus optional ESP32 IoT sensor ingestion.
- **Personal Exposure & Routine Planner:** Computes deterministic $E_{\text{rel}} = \sum C_i \cdot t_i \cdot f_{\text{activity}} \cdot (1 - \eta_{\text{mask}})$ across family roles and compares Fastest vs. Lower-Exposure vs. Balanced routes.
- **Transparent Impact Tracker:** Keeps metrics blank (`--`) until real actions are logged; separates personal exposure reduction from ARAI/CEA/IPCC $\text{CO}_2\text{e}$ emission savings.
- **Evidence-Grounded Gemini RAG Assistant:** Grounds Gemini responses with retrieved WHO (2024), CPCB, Thakur & Patel (2023), CEEW, and IPCC citations (plus deterministic fallback).

## Quick Start

### 1. Configure `.env`
Fill in your keys in `.env` (see `.env.example` for descriptions).

### 2. Run Backend (FastAPI)
```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

### 3. Run Backend Tests
```powershell
$env:PYTHONPATH="backend"; .venv\Scripts\pytest.exe backend\tests
```

### 4. Train Historical ML Forecaster (Optional)
```powershell
$env:PYTHONPATH="backend"; .venv\Scripts\python.exe -m app.ml.train_forecaster
```

### 5. Run Frontend (React + Vite + Tailwind)
```powershell
npm --prefix frontend run dev
```
