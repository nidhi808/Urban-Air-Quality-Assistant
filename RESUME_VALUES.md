# Verified Resume Audit (`RESUME_VALUES.md`)

Audit conducted across:
1. **VayuMitra:** `C:\Users\Nidhi Vekhande\Desktop\Urban-Air-Quality-Assistant`
2. **Solar Flare Forecasting & Nowcasting:** `C:\Users\Nidhi Vekhande\OneDrive\Desktop\Forecasting-and-or-Nowcasting-of-Solar-Flares`
3. **AyurBot:** `C:\Users\Nidhi Vekhande\Downloads\Ayurveda-Chatbot`

---

## 1. Project 1: VayuMitra (`Urban-Air-Quality-Assistant`)

| Item | Value | Status | Evidence |
| :--- | :--- | :--- | :--- |
| Backend test suite (`pytest`) | **82 passed, 0 failed, 0 skipped** (4 `Pandas4Warning` in `features.py:77`) | MEASURED | `cd backend; python -m pytest -q tests/` -> `82 passed, 4 warnings in 18.51s` |
| Number of cities | **7** (`delhi`, `mumbai`, `pune`, `bengaluru`, `nashik`, `thane`, `vasind`) | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:18-26`, `eval_results/vayumitra_audit.json` |
| Number of features | **28** (`FEATURE_COLUMNS`) | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:37-66`, `backend/app/ml/features.py` |
| Hourly rows (raw / usable / per city) | **177,576 raw**, **177,240 usable** (`336` edge NaN dropped; **25,320** per city) | READ FROM ARTIFACT & MEASURED | `ml_artifacts/forecaster_metrics.json:14-36`, `eval_results/vayumitra_audit.json` |
| Overall dataset archive range | `2024-01-02 00:00:00` to `2026-11-21 23:00:00` (IST) | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:5-7` |
| Split sizes (70% / 15% / 15% chronological) | Train: **124,067**, Val: **26,587**, Test: **26,586** | READ FROM ARTIFACT & MEASURED | `ml_artifacts/forecaster_metrics.json:67,118-120`, `eval_results/vayumitra_audit.json` |
| Train / Val / Test date ranges | Train: `2024-01-02 00:00:00` to `2026-01-09 11:00:00`; Val: `2026-01-09 11:00:00` to `2026-06-16 17:00:00`; Test: `2026-06-16 18:00:00` to `2026-11-21 23:00:00` | MEASURED | `eval_results/audit_vayumitra.py` reproducing `backend/app/ml/train_forecaster.py:190-197` (`eval_results/vayumitra_audit.json`) |
| +1h Test: Persistence vs XGBoost (`n = 26,586`) | Persistence MAE **2.26**, RMSE **4.6**, R² **0.978** vs XGBoost MAE **1.58**, RMSE **3.52**, R² **0.987** | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:74-109` |
| +6h Test: Persistence vs XGBoost (`n = 26,586`) | Persistence MAE **8.6**, RMSE **15.68**, R² **0.75** vs XGBoost MAE **6.14**, RMSE **11.12**, R² **0.874** | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:122-156` |
| +24h Test: Persistence vs XGBoost (`n = 26,586`) | Persistence MAE **8.5**, RMSE **15.92**, R² **0.745** vs XGBoost MAE **7.89**, RMSE **14.3**, R² **0.794** | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:169-203` |
| MAE % reduction vs Persistence (`+1h / +6h / +24h`) | **+1h: 30.09%** (`30.0885%`), **+6h: 28.60%** (`28.6047%`), **+24h: 7.18%** (`7.1765%`) | MEASURED | `eval_results/audit_vayumitra.py` (`eval_results/vayumitra_audit.json`) |
| LOCO +1h per-city MAE vs Persistence (mean `1.83` vs `2.52`) | `delhi`: 4.61 vs 6.05; `mumbai`: 1.39 vs 2.03; `pune`: 1.44 vs 2.16; `bengaluru`: 1.42 vs 1.98; `nashik`: 1.22 vs 1.62; `thane`: 1.41 vs 2.03; `vasind`: 1.29 vs 1.74 (**all 7 beat persistence**) | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:218-288` |
| LOCO +6h per-city MAE vs Persistence (mean `7.81` vs `9.89`) | `delhi`: 20.88 vs 24.72; `mumbai`: 5.61 vs 7.43; `pune`: 5.84 vs 8.96; `bengaluru`: 5.15 vs 7.34; `nashik`: 4.95 vs 6.41; `thane`: 5.76 vs 7.43; `vasind`: 6.47 vs 6.91 (**all 7 beat persistence**) | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:290-361` |
| LOCO +24h per-city MAE vs Persistence (mean `9.60` vs `9.55`) | `delhi`: **25.31 vs 22.25 (FAILS)**; `vasind`: **7.27 vs 7.26 (FAILS)**; `mumbai`: 7.51 vs 8.33; `pune`: 6.89 vs 7.33; `bengaluru`: 6.26 vs 6.60; `nashik`: 6.44 vs 6.77; `thane`: 7.49 vs 8.33 | READ FROM ARTIFACT & MEASURED | `ml_artifacts/forecaster_metrics.json:362-433`; verified by Python comparison loop |
| Training data source | **Open-Meteo CAMS Air Quality Archive (`pm2_5`) + ERA5 Reanalysis** (modeled atmospheric grid, NOT physical CPCB ground stations) | READ FROM ARTIFACT | `ml_artifacts/forecaster_metrics.json:4,521`, `backend/app/ml/train_forecaster.py:43-68` |
| RAG retrieval method & corpus size | **TF-IDF** (`TfidfVectorizer(stop_words="english", ngram_range=(1, 2))` + cosine similarity + keyword boosts; no embeddings, no BM25); **10 documents** | READ FROM ARTIFACT | `backend/app/rag/retriever.py:12-16,135-140`, `backend/app/rag/knowledge_base/scientific_corpus.json` (`len == 10`) |

---

## 2. Project 2: Solar Flare Forecasting & Nowcasting (`Forecasting-and-or-Nowcasting-of-Solar-Flares`)

| Item | Value | Status | Evidence |
| :--- | :--- | :--- | :--- |
| Data source actually used to train `models/` | **832 GOES XRS NetCDF files** (`g16`: 828, `g17`: 2, `g18`: 2) mapped/renamed to `flux_solexs` / `flux_hel1os` (`train_real_goes.py:79-83`). Local FITS files (`aditya_solexs_level1_20260703.fits`: 85,041 rows @ 1s; `aditya_hel1os_level1_20260703.fits`: 42,498 rows @ 2s) are **synthetic mock data** (`mock_generator.py`) | MEASURED | `src/train_real_goes.py:72-83`, `src/app.py:98-105`, `eval_results/solar_flare_audit.json` |
| GOES dataset date range & row count | `2023-01-01 00:00:00` to `2025-04-06 23:59:00`; **1,450,079 rows** | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| GOES sampling cadence | **60.0 s** (1-minute average; `1,189,438` diffs equal to `60.0 s`; minor sub-minute gaps/overlaps on `g16/g17/g18` transition `2023-01-09`) | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| Flare events & class distribution (`detect_flares_rule_based(..., dt=60)`) | **4,099 events** total (`2,156` SoLEXS-labeled SXR, `1,943` HEL1OS-labeled HXR): `M-Class Equivalent`: **1,237**, `M-Class`: **1,156**, `C-Class`: **933**, `C-Class Equivalent`: **509**, `X-Class Equivalent`: **197**, `X-Class`: **67** | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| Split method & sizes | **Chronological 70% Train / 30% Test (no validation split)**: Train = **1,015,055** (`2023-01-01 00:00:00`–`2024-06-08 21:35:00`, `46,642` pos), Val = **0**, Test = **435,024** (`2024-06-08 21:36:00`–`2025-04-06 23:59:00`, `29,569` pos; CNN-LSTM seq test = **434,964**, `29,569` pos) | MEASURED | `src/train_real_goes.py:102-103`, `eval_results/solar_flare_audit.json` |
| Data leakage flags | (1) **Decision threshold `best_threshold` is tuned directly on the TEST set** (`train_real_goes.py:145,255`); (2) Savitzky-Golay filter (`goes_parser.py:76-77`), `.ffill().bfill()`, event detection, and rolling/gradient features (`train_real_goes.py:92-100`) run on full concatenated series before `split_idx`; (3) `models/cnn_lstm_model.pt` (`2026-07-19`) is newer than `models/model_metrics.json` (`2026-07-14`) and appears overwritten by a mock-data run | READ FROM ARTIFACT & MEASURED | `src/train_real_goes.py:92-103,145,255`, `src/data/goes_parser.py:36-37,76-77`, `Get-ChildItem models` |
| **Random Forest** model metrics | **NOT FOUND (not implemented in code)** — `MLNowcaster` actually instantiates `XGBClassifier` (`nowcaster.py:174`) | NOT FOUND | `src/nowcasting/nowcaster.py:166-175`, `joblib.load('models/nowcaster_model.joblib')` (`<class 'xgboost.sklearn.XGBClassifier'>`) |
| **MLNowcaster (`XGBClassifier`)** test metrics (4-class Quiet/C/M/X) | Macro P/R/F1: **0.7723 / 0.6525 / 0.6937**; Weighted P/R/F1: **0.9742 / 0.9771 / 0.9746**; OVR Macro ROC-AUC: **0.9566**. Active-flare vs Quiet (`>0` vs `0`): `TN=415,339, FP=1,810, FN=7,031, TP=10,844`, Precision **0.8570**, Recall **0.6067**, F1 **0.7104**, ROC-AUC **0.9554**, TSS **0.6023** | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| **XGBoost Forecaster** test metrics (`models/xgboost_forecaster.json`) | At TSS-optimal threshold (`0.5763`): `TN=259,410, FP=146,045, FN=12,184, TP=17,385`, Precision **0.1064**, Recall **0.5879**, F1 **0.1802**, ROC-AUC **0.6566**, TSS **0.2277**. At `0.5`: P **0.0958**, R **0.7087**, F1 **0.1687**, ROC-AUC **0.6566**, TSS **0.2207** | READ FROM ARTIFACT & MEASURED | `models/model_metrics.json:2-10`, `eval_results/solar_flare_audit.py` |
| **CNN-LSTM Forecaster** (`models/model_metrics.json` artifact vs current `models/cnn_lstm_model.pt`) | **In `models/model_metrics.json` (`2026-07-14`):** Recall/Sens **0.4247**, Spec **0.6888**, FARatio **0.9095** (Precision **0.0905**, derived F1 **0.1492**), ROC-AUC **0.5447**, TSS **0.1135** (CM counts **NOT FOUND** in JSON). **Measured on current `models/cnn_lstm_model.pt` (`2026-07-19`):** `TN=0, FP=405,395, FN=0, TP=29,569`, P **0.0680**, R **1.0000**, F1 **0.1273**, ROC-AUC **0.4783**, TSS **0.0000** | READ FROM ARTIFACT & MEASURED | `models/model_metrics.json:11-19`, `eval_results/audit_solar_flare.py` |
| Baseline: **Majority class** (all 0) **[newly added in `eval_results/`]** | `TN=405,455, FP=0, FN=29,569, TP=0`, Precision **0.0000**, Recall **0.0000**, F1 **0.0000**, ROC-AUC **0.5000**, TSS **0.0000** | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| Baseline: **Persistence** (`flux_solexs_clean >= 1e-6`) **[newly added in `eval_results/`]** | `TN=13,732, FP=391,723, FN=346, TP=29,223`, Precision **0.0694**, Recall **0.9883**, F1 **0.1297**, ROC-AUC **0.6563**, TSS **0.0222** | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| Forecast horizon & CNN-LSTM window length | Horizon in code: **`[t + 15 min, t + 45 min]`** (`lead_time_minutes=15`, `forecast_window_minutes=30`); CNN-LSTM `seq_len` = **60 steps** (`60` min on GOES 1-min cadence; `60` s on 1s telemetry) | READ FROM ARTIFACT | `src/forecasting/forecaster.py:58,76-77,137` |
| Nowcasting & forecasting latency (20-run avg, CPU) | Rule-based nowcaster (600 rows): **3.84 ms**; MLNowcaster (600 rows): **38.62 ms**; XGBForecaster + feature eng (3,600 rows): **43.11 ms**; CNN-LSTM + feature eng (3,600 rows): **35.06 ms** | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| Top 5 features (`XGBForecaster`) | `hxr_max_60m` (**0.0807**), `sxr_max_10m` (**0.0766**), `sxr_std_60m` (**0.0612**), `flux_solexs_clean` (**0.0596**), `hxr_mean_5m` (**0.0559**) | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |
| Top 5 features (`MLNowcaster`) | `flux_hel1os_clean` (**0.3802**), `deriv2_sxr` (**0.2404**), `deriv_sxr` (**0.0734**), `deriv_hxr` (**0.0662**), `flux_hxr_5m_mean` (**0.0630**) | MEASURED | `eval_results/audit_solar_flare.py` (`eval_results/solar_flare_audit.json`) |

---

## 3. Project 3: AyurBot (`Ayurveda-Chatbot`)

| Item | Value | Status | Evidence |
| :--- | :--- | :--- | :--- |
| Corpus source files & chunks | **4 JSON corpus files** (`classical_texts.json`: 15, `fundamentals.json`: 11, `herbs.json`: 12, `lifestyle.json`: 7) across **29 unique classical/AYUSH `source` citations**; **45 chunks** total (`45` unique titles) | MEASURED | `backend/data/corpus/*.json`, `backend/data/indices/vector_index.json` |
| Languages supported (verified in code) | **4** in `detect_language` (`en`, `hi`/Hinglish, `mr`/Romanized Marathi, `sa`); **3** in safety refusals & consultation protocols (`en`, `hi`, `mr`); **7** in LLM prompt generator & UI selector (`en`, `hi`, `sa`, `mr`, `gu`, `ta`, `te` + `auto`) | READ FROM ARTIFACT | `backend/app/rag/multilingual.py:22-50,193-238`, `backend/app/safety.py:69-118`, `frontend/src/components/Header.jsx:17-26` |
| BM25 retrieval implementation | **Implemented** (`BM25Okapi` via `rank-bm25>=0.2.2`, Sanskrit plural stemming + stopword filtering) | READ FROM ARTIFACT | `backend/app/rag/bm25_retriever.py:3-49` |
| Dense retrieval, embedding model & vector store | **Implemented**: `gemini-embedding-001` (`3072`-dim in `vector_index.json`) with `128`-dim MD5/SHA-256 hash fallback; stored in **custom JSON + NumPy cosine dot-product flat store** (`backend/data/indices/vector_index.json`, no FAISS/Chroma) | READ FROM ARTIFACT & MEASURED | `backend/app/config.py:25`, `backend/app/rag/embeddings.py:8-94`, `backend/app/rag/vector_store.py:9-90` (`vec_dim=3072`) |
| Reciprocal Rank Fusion (RRF) implementation | **Implemented**: `rrf_k = 60`, `1.0 / (60 + rank)` for dense, `(1.0 / (60 + rank)) * 1.5` for BM25, plus `1.35x` active-category boost | READ FROM ARTIFACT | `backend/app/rag/hybrid_retriever.py:6-74` |
| Retrieval eval: **BM25-only** (`n = 25`, **self-built, needs manual review**) | Recall@3 = **0.8400**, Recall@5 = **1.0000**, MRR = **0.7960** | MEASURED | `eval_results/eval_retrieval.py` (`eval_results/ayurbot_retrieval_eval.json`) |
| Retrieval eval: **Dense-only** (`n = 25`, `gemini-embedding-001`, **self-built, needs manual review**) | Recall@3 = **1.0000**, Recall@5 = **1.0000**, MRR = **0.9800** | MEASURED | `eval_results/eval_retrieval.py` (`eval_results/ayurbot_retrieval_eval.json`) |
| Retrieval eval: **Hybrid (RRF)** (`n = 25`, **self-built, needs manual review**) | Recall@3 = **1.0000**, Recall@5 = **1.0000**, MRR = **0.8333** | MEASURED | `eval_results/eval_retrieval.py` (`eval_results/ayurbot_retrieval_eval.json`) |
| Existing benchmark (`backend/data/evaluation_questions.json`) | **12 questions** (`9` keyword-checked retrieval, `3` safety); `backend/evaluate.py` timed out after 90s on live LLM generation | READ FROM ARTIFACT & NOT FOUND | `backend/data/evaluation_questions.json` (`len == 12`), `backend/evaluate.py` (cancelled at 90s) |
| Whisper.cpp model size | **`tiny`** (`WhisperCppTranscriber(model_name="tiny")`; `ggml-tiny.bin` cached locally in `AppData\Local\pywhispercpp\pywhispercpp\models\`). **Note:** Gemini multimodal runs *first* when `GEMINI_API_KEY` is set; `whisper.cpp` runs only as fallback | READ FROM ARTIFACT | `backend/app/rag/transcriber.py:28,56-130` |
| Whisper.cpp measured latency / WER | **NOT FOUND** (zero audio test files or reference transcripts exist in the repository) | NOT FOUND | `Get-ChildItem -Include *.wav,*.mp3,*.m4a,*.ogg,*.flac` returned 0 files |
| Medical-safety guardrails in code | (1) `SafetyClassifier.classify_input`: 18 `EMERGENCY_KEYWORDS` + 14 `PRESCRIPTION_KEYWORDS` regex refusals (`en`, `hi`, `mr`); (2) `SafetyClassifier.validate_output`: enforces educational disclaimer if missing; (3) `SYSTEM_PROMPT`: forbids diagnosis/prescribing; (4) `HybridRetriever`: abstains when `max_bm25 == 0` and `max_vector < 0.36` | READ FROM ARTIFACT | `backend/app/safety.py:5-132`, `backend/app/rag/generator.py:7-20`, `backend/app/rag/hybrid_retriever.py:28-45` |

---

## 4. CLAIM MISMATCHES (Resume vs. Code)

### VayuMitra
- **"fails at +24h on held-out Delhi"**: Incomplete — at `+24h`, LOCO fails to beat persistence on **two** held-out cities: `delhi` (**25.31 vs 22.25**) **and `vasind`** (**7.27 vs 7.26**).
- **Training data provenance nuance**: The 177,240 training rows come from **Open-Meteo CAMS + ERA5 modeled reanalysis grids**, not physical CPCB/OpenAQ ground-station telemetry (`ml_artifacts/forecaster_metrics.json:4,521`).

### Solar Flare
- **"SoLEXS + HEL1OS telemetry"**: Misleading for model training — `models/xgboost_forecaster.json`, `models/nowcaster_model.joblib`, and `models/model_metrics.json` were trained on **GOES-16/17/18 1-minute NetCDF files** (`data/goes/*.nc`) with columns renamed to `flux_solexs` / `flux_hel1os` (`src/train_real_goes.py:79-83`). The local `aditya_solexs_level1_*.fits` / `aditya_hel1os_level1_*.fits` files are **synthetic 1-day mock files** (`src/app.py:98-105`, `src/data/mock_generator.py`).
- **"Random Forest classification"**: **False in current code** — `MLNowcaster` (`src/nowcasting/nowcaster.py:174`) actually uses **`XGBClassifier`**, despite outdated docstring/comments mentioning Random Forest. No `RandomForestClassifier` exists in the codebase.
- **Forecasting performance & leakage caveat**: Code forecasts **`15–45 min`** ahead (`[t+15m, t+45m]`), though `train.py:287` / `app.py:273` comments say `15–30 min`. On GOES test data, `XGBForecaster` ROC-AUC (`0.6566`) barely differs from flux persistence (`0.6563`), decision thresholds are tuned on the test set (`train_real_goes.py:145,255`), and the current `models/cnn_lstm_model.pt` on disk collapses to predicting all positives (`TSS = 0.0`, `ROC-AUC = 0.4783`).
- *(Verified accurate: `cadence_sync`, gap handling, `apply_savgol_filter`, `XGBForecaster`, `CNNLSTMForecaster`, and React + `plotly.js-dist-min` dashboard all exist in code.)*

### AyurBot
- **"Whisper.cpp offline speech-to-text"**: Partially contradicted by execution order — `WhisperCppTranscriber.transcribe_file()` (`backend/app/rag/transcriber.py:62-110`) calls **online Google Gemini multimodal (`gemini-3.1-flash-lite` / `gemini-2.5-flash-lite`) first** when `GEMINI_API_KEY` is present, and uses `whisper.cpp` (`tiny`) only as a fallback.
- **"multilingual"**: Uneven across layers — `gu`, `ta`, `te` exist only in LLM prompt instructions and UI dropdown (`multilingual.py:220-234`, `Header.jsx:22-24`), while `detect_language` handles only 4 (`en`, `hi`, `mr`, `sa`), and `SafetyClassifier` / `AyurvedicConsultationEngine` handle only 3 (`en`, `hi`, `mr`).
- **"safety guardrails" vs `consultation.py`**: `SafetyClassifier` blocks direct dosage queries, yet `AyurvedicConsultationEngine.generate_tailored_protocol()` (`backend/app/rag/consultation.py:400-507`) automatically emits concrete template dosages (e.g., `"3-5g Triphala Churna"`, `"1/2 teaspoon Ashwagandha"`, `"1-2 Neem capsules"`) after symptom intake.
- *(Verified accurate: `BM25Okapi`, dense `gemini-embedding-001` cosine search, and `HybridRetriever` RRF are all implemented.)*

---

## 5. SECURITY FINDINGS (File Names Only)

- **VayuMitra (`Urban-Air-Quality-Assistant`):**
  - Untracked working tree (ignored by `.gitignore`): `.env`
  - Committed template (no secrets): `.env.example`
  - Git history (`55ffad8` and earlier; untracked in `e20c349`, still present in git history and local disk): `data/urban_aq.db-shm`, `data/urban_aq.db-wal` (and untracked local `data/urban_aq.db`)
  - Tracked source/config scan for API keys/private keys: **none found**
- **Solar Flare (`Forecasting-and-or-Nowcasting-of-Solar-Flares`):**
  - Tracked and working-tree scan for `.env`, service accounts, private keys: **none found**
- **AyurBot (`Ayurveda-Chatbot`):**
  - Untracked working tree (ignored by `.gitignore:32`): `.env`
  - Committed template (no secrets): `.env.example`
  - Tracked git history scan for `.env`, service accounts, private keys: **none found**

---

## 6. NEEDS MY INPUT (`NOT FOUND` Values & Exact Steps)

1. **Solar Flare — `Random Forest classification` test metrics (`precision, recall, F1, ROC-AUC, TSS`):**
   - **Why `NOT FOUND`:** `MLNowcaster` in `src/nowcasting/nowcaster.py:174` uses `XGBClassifier`; no `RandomForestClassifier` is implemented anywhere in the codebase.
   - **Exact step needed:** Either remove "Random Forest" from your resume (say `XGBClassifier nowcasting` instead), or implement/train a `sklearn.ensemble.RandomForestClassifier` in `eval_results/` on the GOES split if you intend to compare it.
2. **Solar Flare — Clean (non-leaking) `CNN-LSTM` test metrics & confusion matrix:**
   - **Why `NOT FOUND` for confusion matrix in JSON & mismatched `.pt` checkpoint:** `models/model_metrics.json` omits the confusion matrix, and `models/cnn_lstm_model.pt` (`2026-07-19`) was overwritten after `model_metrics.json` (`2026-07-14`) with weights that predict positive on 100% of GOES test sequences. Furthermore, `src/train_real_goes.py` tunes decision thresholds on the test set.
   - **Exact step needed:** Re-run `src/train_real_goes.py` (ideally after moving `find_optimal_threshold` onto a validation split prior to the test set and logging the confusion matrix) to obtain reproducible, non-leaked `CNN-LSTM` and `XGBoost` test metrics.
3. **AyurBot — `Whisper.cpp` measured latency & Word Error Rate (WER):**
   - **Why `NOT FOUND`:** Zero `.wav`/`.mp3`/`.m4a`/`.ogg`/`.flac` test clips or ground-truth transcripts exist in `Ayurveda-Chatbot`.
   - **Exact step needed:** Place a labeled set of 16 kHz `.wav` recordings + reference transcript text file inside `Ayurveda-Chatbot/eval_results/` and benchmark `WhisperCppTranscriber(model_name="tiny")` directly (bypassing the Gemini audio branch) to measure offline latency and WER.
4. **AyurBot — Manual review of the 25-query retrieval benchmark (`eval_results/ayurbot_retrieval_eval.json`):**
   - **Exact step needed:** Review `EVAL_QUERIES` and their `relevant` chunk IDs in `C:\Users\Nidhi Vekhande\Downloads\Ayurveda-Chatbot\eval_results\eval_retrieval.py` (flagged *self-built, needs my manual review*) before citing `Recall@3`, `Recall@5`, or `MRR` externally.
