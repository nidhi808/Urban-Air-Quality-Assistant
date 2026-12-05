# VayuMitra — Docker, Google Sign-In, SQLite & Kali Linux Implementation Guide

This guide documents the **implemented and verified** Docker architecture, detailed Mermaid system/auth/database diagrams, Google Sign-In flow, SQLite inspection steps, and Kali Linux (`WSL2`) environment details for **Urban Air Quality Assistant (`VayuMitra`)**.

---

## 1. Current Verified System State

| Component | Status | Verified Details |
| :--- | :--- | :--- |
| **Docker Engine / CLI** | Running | `Docker 29.10.1` (`build c48360f`), `Docker Compose v5.8.1`, `Docker Desktop 4.101.0` |
| **`backend` container** | Healthy (`Up`) | `urban-air-quality-assistant-backend:latest` (`848 MB`), `python:3.12-slim`, non-root `appuser`, port `127.0.0.1:8000->8000` |
| **`web` container** | Healthy (`Up`) | `urban-air-quality-assistant-web:latest`, `nginx:1.27-alpine` serving React Vite bundle on port `80` (`http://localhost`) |
| **XGBoost CPU runtime** | Verified | `xgboost-cpu==3.4.1` (`5.8 MB` Linux wheel, zero `nvidia-nccl-cu13` / CUDA), loads `pm25_forecaster.joblib` horizons `[1, 6, 24]` |
| **Backend test suite** | Passing | **83 passed, 4 warnings** (`clean_py312_venv`, Python `3.12.4`), including Google Sign-In tests |
| **Frontend build** | Passing | `npm run build` (`vite v6.4.6`, `2051 modules`, built cleanly inside `web` container) |
| **SQLite database** | Live (WAL mode) | `data/urban_aq.db` mounted into `/app/data/urban_aq.db` (`8` tables, additive `users` OAuth columns migrated) |

---

## 2. Detailed System & Container Architecture Diagrams

### A. Runtime Docker Compose Network, Storage & External Data Flow

```mermaid
flowchart LR
    Browser["User Browser - http://localhost"] -->|Port 80 HTTP| Nginx["web Container - nginx:1.27-alpine"]

    subgraph DockerNet["Docker Compose Network - urban-air-quality-assistant_default"]
        Nginx -->|"GET / or /assets/ static SPA"| StaticSPA["/usr/share/nginx/html - React + Vite"]
        Nginx -->|"GET/POST /api/* rate limit 20r/s burst 30"| Backend["backend Container - FastAPI + Uvicorn 1 worker :8000"]
    end

    Backend -->|"Read/Write SQLite WAL"| VolData["Host Volume ./data -> /app/data/urban_aq.db"]
    Backend -->|"Read-Only Model Artifacts"| VolML["Host Volume ./ml_artifacts -> /app/ml_artifacts:ro"]
    Backend -->|"L1 In-Memory + Optional L2"| Redis["Optional Redis L2 Cache"]

    Browser -.->|"OAuth Popup / GSI Script"| GoogleGSI["Google Identity Services - accounts.google.com/gsi/client"]
    Backend -->|"Verify ID Token Signature"| GoogleCerts["Google OAuth2 JWKS / Token Verify"]
    Backend -->|"Live AQI + Weather + Forecast"| AQIApis["Open-Meteo CAMS/ERA5 + OpenAQ + WAQI + CPCB OGD"]
    Backend -->|"Grounded RAG Explanations"| Gemini["Google Gemini API"]
```

**Port & Security Routing Summary (`docker-compose.yml` + `nginx/nginx.conf`):**
* **`web` (`0.0.0.0:80->80`):** Serves static React assets (`expires 30d` on `/assets/`, `try_files $uri $uri/ /index.html` for SPA routes), adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and rate-limits `/api/` (`20r/s`, `burst=30`, `nodelay`).
* **`backend` (`127.0.0.1:8000->8000`):** Bound only to loopback (`127.0.0.1`) on host so external LAN traffic cannot bypass Nginx; runs as non-root `appuser` with `HEALTHCHECK` polling `http://127.0.0.1:8000/api/health` every `30s`.
* **Persistent storage:** `./data:/app/data` (SQLite WAL files survive container rebuilds) and `./ml_artifacts:/app/ml_artifacts:ro` (read-only trained `.joblib` + `forecaster_metrics.json`).

---

### B. Multi-Stage Docker Build Pipeline & What Was Fixed

```mermaid
flowchart TD
    subgraph BackendBuild["Backend Image Build - backend/Dockerfile"]
        B1["FROM python:3.12-slim"] --> B2["apt-get install libgomp1 OpenMP"]
        B2 --> B3["COPY backend/requirements.txt"]
        B3 --> B4["pip install -r backend/requirements.txt + python -m pip check"]
        B4 --> B5["Switch: xgboost-cpu==3.4.1 5.8MB instead of xgboost+nvidia-nccl 255MB"]
        B5 --> B6["Create non-root appuser + COPY app and ml_artifacts"]
        B6 --> B7["Fix CMD: Quote UVICORN_WORKERS and FORWARDED_ALLOW_IPS"]
    end

    subgraph WebBuild["Frontend Image Build - frontend/Dockerfile"]
        W1["Stage 1: FROM node:22-alpine AS builder"] --> W2["COPY package*.json + npm ci 125 pkgs"]
        W2 --> W3["ARG VITE_API_BASE_URL='' for same-origin Nginx /api"]
        W3 --> W4["npm run build -> /app/dist"]
        W4 --> W5["Stage 2: FROM nginx:1.27-alpine"]
        W5 --> W6["COPY /app/dist + COPY nginx/nginx.conf -> Port 80"]
    end

    BackendBuild -->|"Depends on service_healthy"| ComposeUp["docker compose up -d"]
    WebBuild --> ComposeUp
```

#### Exact Root Causes Fixed
1. **Stalled 30-minute build (`xgboost==3.4.1` → `xgboost-cpu==3.4.1`):**
   - Standard Linux `xgboost==3.4.1` declares `nvidia-nccl-cu13` (`~197 MB`) plus a `57.62 MB` CUDA wheel.
   - Switching to `xgboost-cpu==3.4.1` drops image dependencies down to the `5.8 MB` CPU wheel with identical `XGBRegressor` predictions across `[1, 6, 24]` horizons and passes `python -m pip check`.
   - `.dockerignore` excludes `backend/wheels/` (`57.62 MB`), keeping Docker build context at `~2.54 MB`.
2. **Container startup crash (`Error: Got unexpected extra arguments (data ml_artifacts)`):**
   - Unquoted `${FORWARDED_ALLOW_IPS:-*}` inside `CMD ["sh", "-c", "..."]` in `backend/Dockerfile` caused `*` inside `WORKDIR /app` to shell-glob into `backend data ml_artifacts`.
   - Quoting `"${UVICORN_WORKERS:-1}"` and `"${FORWARDED_ALLOW_IPS:-*}"` resolved it cleanly.
3. **BuildKit Hub metadata TLS issue (`x509: certificate signed by unknown authority`):**
   - Pulling base images directly via Docker daemon (`docker pull`) + selecting `docker buildx use default` avoids BuildKit client metadata verification failures under proxy/local CA environments.

---

## 3. Authentication & Google Sign-In Flow Diagram

### A. End-to-End Local & Google Sign-In Sequence (`AuthPanel.jsx` → `auth.py`)

```mermaid
sequenceDiagram
    actor User
    participant UI as AuthPanel.jsx
    participant GIS as Google Identity Services
    participant API as FastAPI main.py + auth.py
    participant DB as SQLite urban_aq.db

    User->>UI: Click Sign In / Register
    UI->>API: GET /api/auth/google/config
    API-->>UI: enabled true/false + GOOGLE_CLIENT_ID

    alt Google Sign-In Configured (enabled = true)
        UI->>GIS: Load gsi/client + renderButton
        User->>GIS: Choose Google account
        GIS-->>UI: Signed Google ID Token JWT
        UI->>API: POST /api/auth/google with credential
        API->>API: Check IP rate limit + verify_oauth2_token
        Note right of API: Verifies signature, iss, aud=GOOGLE_CLIENT_ID, email_verified=True
        API->>DB: Lookup UserRow by google_sub or email
        alt Existing google_sub
            DB-->>API: Return active Google UserRow
        else Email already belongs to local password user
            API-->>UI: 409 Conflict - Sign in with password instead
        else New Google User
            API->>DB: Insert UserRow auth_provider=google + ProfileRow
        end
    else Email + Password Login
        UI->>API: POST /api/auth/login
        API->>DB: Lookup email + verify Argon2id hash
        Note right of API: Accounts with password_hash starting with '!' fail safely
    end

    API->>DB: Create SessionRow SHA-256 token_hash + csrf_token
    API-->>UI: 200 AuthSessionResponse + Set-Cookie vayumitra_session HttpOnly
    Note over UI,API: All future POST/PUT/DELETE send HttpOnly cookie + X-CSRF-Token header
```

### B. Security Invariants Enforced on Authentication
* **No client-trusted identity:** The backend never trusts raw email/user claims from the frontend; `POST /api/auth/google` verifies the Google JWT cryptographically with Google's public keys via `google.oauth2.id_token.verify_oauth2_token`.
* **Anti-pre-hijacking protection:** Because local password accounts do not require email verification, an existing `local` account with the same email cannot be silently merged or taken over by Google login (`409 Conflict`), and Google-only accounts store `password_hash = "!google-oauth-only"` so password login always fails (`401`).
* **Session & CSRF protection:** Raw session tokens live only in an `HttpOnly`, `SameSite=Lax` cookie (`vayumitra_session`), while the DB stores only its `SHA-256` digest; mutating API requests require matching `X-CSRF-Token` verified with constant-time `hmac.compare_digest`.

---

## 4. SQLite Database Schema & Entity-Relationship Diagram

Your SQLite file (`data/urban_aq.db`) runs in `WAL` mode (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`) and stores **8 tables**:

```mermaid
erDiagram
    users ||--o{ sessions : "has active/revoked"
    users ||--o| household_profiles : "owns owner_user_id"
    users ||--o{ community_reports : "authors"
    household_profiles ||--o{ action_logs : "logs actions"
    household_profiles ||--o{ iot_indoor_readings : "stores sensor readings"

    users {
        string id PK
        string email UK
        string password_hash
        string display_name
        string auth_provider
        string google_sub UK
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    sessions {
        string id PK
        string user_id FK
        string token_hash UK
        string csrf_token
        datetime created_at
        datetime expires_at
        datetime revoked_at
    }

    household_profiles {
        string profile_id PK
        string owner_user_id FK
        text payload_json
        datetime updated_at
    }

    action_logs {
        int id PK
        string profile_id
        string action_id
        int occurrences
        float distance_km
        string replaced_mode
        string chosen_mode
        float duration_minutes
        datetime created_at
    }

    community_reports {
        int id PK
        string city_id
        string author_user_id
        string neighborhood
        string observation_type
        string severity
        text note
        datetime created_at
    }

    iot_indoor_readings {
        int id PK
        string profile_id
        float pm25
        float co2_ppm
        float temperature_c
        float humidity_pct
        datetime created_at
    }

    auth_rate_limits {
        string bucket_key PK
        datetime window_started_at
        int attempt_count
        datetime blocked_until
    }

    historical_observations {
        int id PK
        string station_name
        string city_name
        string provider
        float latitude
        float longitude
        float pm25
        int naqi
        float temperature_c
        float humidity_pct
        float wind_speed_kmh
        string observed_hour_ist
        datetime created_at
    }
```

### How to View the SQLite Database Stepwise

#### Option A — Visual GUI in VS Code / Antigravity (Recommended)
1. Press `Ctrl+Shift+X` to open **Extensions**.
2. Install **SQLite Viewer** (by *Florian Klampfer*).
3. In the left Explorer sidebar, open `data/` and click `urban_aq.db`.
4. Switch between tables (`users`, `sessions`, `household_profiles`, `historical_observations`, etc.) in the UI.

#### Option B — DB Browser for SQLite (Desktop App)
1. Download **DB Browser for SQLite** (`https://sqlitebrowser.org/`).
2. Click **Open Database** → select `c:\Users\Nidhi Vekhande\Desktop\Urban-Air-Quality-Assistant\data\urban_aq.db`.
3. Click **Browse Data**. Keep `urban_aq.db-wal` and `urban_aq.db-shm` in `data/` so uncommitted WAL writes are visible.

#### Option C — PowerShell Commands via Running Container (No Extra Install)
1. **List all tables and row counts:**
   ```powershell
   docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print([(r[1], c.execute(f'SELECT COUNT(*) FROM {r[1]}').fetchone()[0]) for r in c.execute('PRAGMA table_list').fetchall() if r[0]=='main' and not r[1].startswith('sqlite_')])"
   ```
2. **Inspect users (including `auth_provider`):**
   ```powershell
   docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print('\n'.join(str(r) for r in c.execute('SELECT id, email, display_name, auth_provider, created_at FROM users').fetchall()))"
   ```
3. **Inspect active sessions (ID & timestamps only):**
   ```powershell
   docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print('\n'.join(str(r) for r in c.execute('SELECT id, user_id, created_at, expires_at, revoked_at FROM sessions').fetchall()))"
   ```
4. **Inspect latest 5 air-quality observations:**
   ```powershell
   docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print('\n'.join(str(r) for r in c.execute('SELECT id, city_name, station_name, provider, pm25, naqi, observed_hour_ist FROM historical_observations ORDER BY id DESC LIMIT 5').fetchall()))"
   ```
5. **Flush WAL writes into `urban_aq.db` before copying/backing up the `.db` file:**
   ```powershell
   docker compose exec backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print(c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall())"
   ```

---

## 5. Stepwise Google Sign-In Configuration (`GOOGLE_CLIENT_ID`)

Right now `GOOGLE_CLIENT_ID` is unset (`{"enabled":false,"client_id":""}`). To turn on live Google login:

1. Open [Google Cloud Console](https://console.cloud.google.com/) → **APIs & Services → Credentials**.
2. Click **Create Credentials → OAuth client ID** (set OAuth Consent Screen to *External* + add your Gmail as a *Test user* if still in Testing mode).
3. Application type: **Web application**.
4. Under **Authorized JavaScript origins**, add:
   * `http://localhost`
   * `http://localhost:5173`
5. Add the Client ID to `.env` (see `.env.example`):
   ```env
   GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
   ```
6. Recreate the `backend` container to load the new `.env` (no image rebuild needed):
   ```powershell
   docker compose up -d --no-build --force-recreate backend
   ```
7. Verify `{"enabled":true,"client_id":"..."}` at `http://localhost/api/auth/google/config`, then sign in at `http://localhost`.

---

## 6. Windows vs WSL2 (`kali-linux` & `docker-desktop`) Architecture

```mermaid
flowchart LR
    WinHost["Windows 11 Host - PowerShell + Docker Desktop 4.101.0"] -->|"Project Files C:/Users/.../Urban-Air-Quality-Assistant"| Repo["Workspace Repo + data/urban_aq.db"]
    WinHost -->|"docker CLI default* / desktop-linux* builder"| WSLDocker["WSL2 Distro: docker-desktop Running"]
    WinHost -->|"wsl -d kali-linux"| WSLKali["WSL2 Distro: kali-linux Python 3.13.15 Running"]
    WSLKali -->|"/mnt/c/Users/.../Urban-Air-Quality-Assistant"| Repo
    WSLKali -->|"docker CLI default* builder only"| WSLDocker
    WSLKali -.->|"Leftover /tmp/xgb-test + /tmp/xgb-venv"| TempClean["Safe to delete in Kali"]
```

### Everyday Docker Operations Cheat Sheet
* **Start built stack:** `docker compose up -d --no-build --wait`
* **Check containers:** `docker compose ps`
* **View logs:** `docker compose logs -f backend` / `docker compose logs -f web`
* **Rebuild after code edits:** `docker compose up -d --build --wait`
* **Stop stack (preserves DB):** `docker compose down`
* **Probe locally (bypassing proxy env vars):** `curl.exe --noproxy "*" http://localhost/api/health`

### Kali Linux Status & Optional Cleanup
* **What was running on `kali-linux`:** Nov 28 `xgboost==3.4.1` Linux wheel downloads (`/tmp/xgb-test`, `/tmp/xgb-venv`, `backend/wheels/`) and Docker build tests (`docker compose build --no-cache`), plus earlier networking commands (`iptables`, `iperf3`, `wireshark`, `traceroute`).
* **External security CLI binaries:** `subfinder`, `httpx`, `nuclei`, `sqlmap`, `nmap`, `ffuf`, and `gobuster` are **not** installed in `kali-linux` `PATH` yet (run `/arsenal` if continuing bug-bounty setup).
* **Optional cleanup once you no longer need the old wheel:**
  ```bash
  # Inside wsl -d kali-linux
  rm -rf /tmp/xgb-test /tmp/xgb-venv /tmp/pip-metadata-* /tmp/pip-unpack-* /tmp/pip-build-tracker-* /tmp/pip-ephem-wheel-cache-* /tmp/pip-install-*
  ```
  ```powershell
  # Inside Windows project folder (57.62 MB unused CUDA wheel)
  Remove-Item -Recurse -Force backend\wheels
  ```

---

## 7. Quick Notes on Docker Updater Error & Kaggle TPU

* **Docker Desktop Updater (`dial tcp: lookup desktop.docker.com: no such host`):** Caused by DNS timeout / IPv6-only CloudFront resolution on mobile/tethered DNS while WSL2 lacks IPv6 routing (your Docker Desktop already updated to `4.101.0` afterward).
* **Kaggle `TPU v5e-8` vs `GPU T4 x2`:**
  * `VayuMitra` uses CPU `XGBRegressor` (`xgboost-cpu==3.4.1`) and does not benefit from TPUs.
  * For PyTorch deep-learning workloads (like the Solar Flare CNN-LSTM), choose **`GPU T4 x2`** unless code uses `torch_xla` or JAX/Flax.

---

## 8. Complete Command Reference — Docker & Kali Linux (Used + Future)

Every command below includes its **exact expected result** observed in this environment so you can run or verify any step reliably in the future.

### 8.1 Docker & Docker Compose Commands (Run in Windows PowerShell)

#### A. Environment, Builder & Compose Validation
| Purpose | Command | Expected Output / Result |
| :--- | :--- | :--- |
| Check Docker CLI & Compose versions | `docker --version; docker compose version` | `Docker version 29.10.1, build c48360f` and `Docker Compose version v5.8.1` |
| Inspect BuildKit builders | `docker buildx ls` | Shows `default` and `desktop-linux*` with status `running`, BuildKit `v0.34.2`, platform `linux/amd64` |
| Switch active BuildKit builder (when metadata `x509` occurs) | `docker buildx use default` | Exits `0` (switches CLI buildx context to `default` inside Docker Desktop) |
| Validate `docker-compose.yml` syntax | `docker compose config --quiet` | Exits `0` with no error output (`COMPOSE_OK=True`) |

#### B. Base Image Pre-Pull (Workaround for `x509` Hub Metadata Error)
Run these before building if `docker compose build` ever reports `tls: failed to verify certificate: x509`:
```powershell
docker pull python:3.12-slim
docker pull node:22-alpine
docker pull nginx:1.27-alpine
```
* **Expected Result:** Each prints `Status: Downloaded newer image for ...` or `Status: Image is up to date for ...` and caches the base images inside Docker Desktop's engine.

#### C. Build, Start, Reload `.env` & Stop Stack
| Purpose | Command | Expected Output / Result |
| :--- | :--- | :--- |
| Build only the backend image | `docker compose build backend` | Installs `xgboost-cpu==3.4.1` (`5.8 MB`, no `nvidia-nccl-cu13`), prints `No broken requirements found.`, ends with `Image urban-air-quality-assistant-backend Built` |
| Build & start full stack and wait for healthcheck | `docker compose up -d --build --wait` | Builds `backend` + `web`, creates `urban-air-quality-assistant_default`, waits until `backend-1 Healthy` and `web-1 Healthy` |
| Fast start without rebuilding images | `docker compose up -d --no-build --wait` | Starts existing `backend-1` and `web-1` in ~2–10 seconds (`Healthy`) |
| Reload `.env` changes (e.g., `GOOGLE_CLIENT_ID`) without rebuilding | `docker compose up -d --no-build --force-recreate backend` | Recreates `backend-1` so new environment variables take effect cleanly |
| Stop containers (preserves `data/urban_aq.db` & images) | `docker compose down` | Stops & removes `backend-1`, `web-1`, and bridge network; host `./data/` remains untouched |

#### D. Live Status, Logs, Resource Stats & Cleanup
| Purpose | Command | Expected Output / Result |
| :--- | :--- | :--- |
| Check running containers | `docker compose ps` | `urban-air-quality-assistant-backend-1` (`Up ... (healthy)`, `127.0.0.1:8000->8000/tcp`) & `urban-air-quality-assistant-web-1` (`Up ...`, `0.0.0.0:80->80/tcp`) |
| List built local images | `docker images` | Shows `urban-air-quality-assistant-backend` (`848MB`), `urban-air-quality-assistant-web` (`~75MB`), `python:3.12-slim` (`179MB`), `node:22-alpine`, `nginx:1.27-alpine` |
| Tail backend or Nginx logs | `docker compose logs backend --tail 40` / `docker compose logs -f web` | Shows `Uvicorn running on http://0.0.0.0:8000`, `200 OK` on `/api/health`, or Nginx worker startup notices |
| Check live CPU & RAM usage | `docker stats --no-stream` | Prints table of `CPU %`, `MEM USAGE / LIMIT`, and `NET I/O` for running containers |
| Inspect Docker disk usage | `docker system df` | Prints `Images`, `Containers`, `Local Volumes`, and `Build Cache` sizes & reclaimable space |
| Clean unused build cache / untagged images | `docker builder prune` / `docker image prune` | Prompts `[y/N]` and frees stale intermediate layers without touching active images |

#### E. Live HTTP Probes & In-Container Python/ML/SQLite Verification
```powershell
# 1. Probe Backend direct (port 8000) & via Nginx proxy (port 80), bypassing any http_proxy env var
curl.exe --noproxy "*" -sS -w "\nSTATUS_8000=%{http_code}\n" http://127.0.0.1:8000/api/health
curl.exe --noproxy "*" -sS -w "\nSTATUS_80_API=%{http_code}\n" http://localhost/api/health
curl.exe --noproxy "*" -sS -w "\nGOOGLE_CFG=%{http_code}\n" http://localhost/api/auth/google/config
curl.exe --noproxy "*" -sS -o NUL -w "WEB=%{http_code}\n" http://localhost/
```
* **Expected Result:** All return HTTP `200`; `/api/health` returns JSON with `"status":"ok","cache_backend":"l1_memory+l2_redis"` and `provider_circuits`; `/api/auth/google/config` returns `{"enabled":false,"client_id":""}` (or `true` after setting `GOOGLE_CLIENT_ID`).

```powershell
# 2. Verify XGBoost CPU 3.4.1 & saved model artifact loading inside backend container
docker compose exec -T backend python -c "import xgboost, numpy, scipy, sklearn; from app.ml.predictor import ARTIFACTS_DIR, _load_outdoor_bundle; b = _load_outdoor_bundle(ARTIFACTS_DIR / 'pm25_forecaster.joblib', 'delhi'); print('xgboost:', xgboost.__version__, 'loaded:', b is not None, 'horizons:', sorted(b['horizon_bundles'].keys()))"
```
* **Expected Result:** `xgboost: 3.4.1 loaded: True horizons: [1, 6, 24]`

```powershell
# 3. Verify clean dependency tree inside backend container
docker compose exec -T backend python -m pip check
```
* **Expected Result:** `No broken requirements found.`

```powershell
# 4. Inspect SQLite users schema migration inside container
docker compose exec -T backend python -c "import sqlite3; c=sqlite3.connect('/app/data/urban_aq.db'); print([r[1] for r in c.execute('PRAGMA table_info(users)').fetchall()])"
```
* **Expected Result:** `['id', 'email', 'password_hash', 'display_name', 'is_active', 'created_at', 'updated_at', 'auth_provider', 'google_sub']`

---

### 8.2 Kali Linux (`WSL2`) Commands (Used + Future Maintenance)

#### A. WSL2 Host Control (Run in Windows PowerShell)
| Purpose | Command | Expected Output / Result |
| :--- | :--- | :--- |
| List WSL2 distros and status | `wsl -l -v` | Shows `* kali-linux   Running   2` and `docker-desktop   Running   2` |
| Enter interactive Kali shell | `wsl -d kali-linux` | Opens Bash/Zsh prompt as `nidhi@DESKTOP-HD0VL09` |
| Check UTC clock sync inside Docker WSL VM | `wsl -d docker-desktop -- date -u` | Matches Windows UTC clock (prevents false TLS `x509` cert expiration errors) |
| Restart hung WSL2 / Docker networking | `wsl --shutdown` | Terminates all WSL2 VMs cleanly (re-launch Docker Desktop afterward) |

#### B. Commands Used Inside `kali-linux` During Project Implementation
```bash
# 1. Navigate to the Windows project folder mounted in Kali
cd "/mnt/c/Users/Nidhi Vekhande/Desktop/Urban-Air-Quality-Assistant"
# Expected: pwd prints /mnt/c/Users/Nidhi Vekhande/Desktop/Urban-Air-Quality-Assistant

# 2. Inspect Linux OS & Python environment in Kali
uname -a && python3 --version
# Expected: Linux DESKTOP-HD0VL09 6.6.87.2-microsoft-standard-WSL2 ... x86_64 GNU/Linux | Python 3.13.15

# 3. Select working BuildKit builder inside Kali (desktop-linux reports protocol error inside Kali)
docker buildx ls
docker buildx use default
# Expected: 'default*' active with BuildKit v0.34.2 (linux/amd64)

# 4. Test TLS & PyPI / Docker Hub reachability from Linux (used to isolate Windows proxy issues)
curl -vI --max-time 10 https://auth.docker.io/token
curl -I --max-time 20 https://pypi.org
curl -I --max-time 20 https://files.pythonhosted.org
# Expected: TLSv1.3 handshake succeeds and endpoints respond (HTTP 200 / 401 token endpoint)

# 5. Historical Nov 28 wheel test commands (superseded by xgboost-cpu==3.4.1 in backend/Dockerfile)
python3 -m venv /tmp/xgb_cpu_linux
/tmp/xgb_cpu_linux/bin/pip install --no-cache-dir -v "xgboost-cpu==3.4.1" > /tmp/xgb_cpu_pip.log 2>&1
grep -iE 'nccl|cuda|nvidia' /tmp/xgb_cpu_pip.log || echo "NO_NCCL_OR_CUDA"
/tmp/xgb_cpu_linux/bin/python -m pip check
# Expected: Downloads 5.53 MiB wheel, prints NO_NCCL_OR_CUDA, and prints No broken requirements found.
```

#### C. Networking & Diagnostic Commands Used Earlier in Kali (`.bash_history`)
| Purpose | Command | Expected Output / Result |
| :--- | :--- | :--- |
| Update Kali APT index | `sudo apt update` | Refreshes Debian/Kali package repositories |
| Install & run bandwidth test (`iperf3`) | `sudo apt install -y iperf3` / `iperf3 -s` / `iperf3 -c 127.0.1.1` | Measures TCP/UDP loopback or LAN throughput in Mbps/Gbps |
| Trace network route / check Kali IP | `traceroute google.com` / `hostname -i` | Prints hop latency path or local WSL2 IPv4 (`172.x.x.x`) |
| Inspect Linux firewall rules | `sudo iptables -L -n -v` | Lists `INPUT`, `FORWARD`, and `OUTPUT` packet counters and rules |

#### D. Kali Linux `/tmp` Cleanup & Future Security Tooling Setup
```bash
# 1. Remove leftover Nov 28 Python/pip temp directories inside Kali /tmp
rm -rf /tmp/xgb-test /tmp/xgb-venv /tmp/xgb_cpu_linux /tmp/xgb_cpu_pip.log \
       /tmp/pip-metadata-* /tmp/pip-unpack-* /tmp/pip-build-tracker-* \
       /tmp/pip-ephem-wheel-cache-* /tmp/pip-install-*
ls -la /tmp
# Expected: Removes stale test venvs and temp pip folders cleanly

# 2. Check which security / bug-bounty CLI tools are currently in Kali PATH
which subfinder httpx nuclei sqlmap nmap ffuf gobuster || echo "MISSING_TOOLS"
# Expected: Currently outputs missing tools; install needed packages or invoke /arsenal

# 3. Install standard Kali core tools if resuming pentest/bounty labs
sudo apt update && sudo apt install -y nmap sqlmap dnsutils curl jq
# Expected: Installs standard Kali networking & assessment binaries into /usr/bin
```

---

### 8.3 Local Test & Git Workflow Commands (Run Before Any Future Push)
```powershell
# 1. Frontend utility tests (Node built-in test runner)
node --test frontend/src/utils/authSession.test.js frontend/src/utils/forecastIdentity.test.js frontend/src/utils/routeComparisonView.test.js frontend/src/utils/sustainableActionPayload.test.js
# Expected: tests 11, pass 11, fail 0

# 2. Frontend production bundle verification
npm --prefix frontend run build
# Expected: 2051 modules transformed, built dist/ cleanly

# 3. Backend pytest suite (Python 3.12+ dev environment)
cd backend
python -m pytest -q tests/
# Expected: 83 passed, 4 warnings (Pandas4Warning on features.py:77)

# 4. Safe Git commit & push check (ensures .env and *.db* stay untracked)
git status --short
git add <changed-files>
git commit -m "Describe verified change"
git push origin main
# Expected: Clean push to https://github.com/nidhi808/Urban-Air-Quality-Assistant.git
```
