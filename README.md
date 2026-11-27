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
