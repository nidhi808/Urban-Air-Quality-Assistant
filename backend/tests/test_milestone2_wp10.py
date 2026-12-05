"""Comprehensive tests for WP10: RAG retrieval, source grounding, LLM fallback, and cache correctness."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

import app.cache as cache_mod
import app.main as main_mod
import app.rate_limit as rl_mod
from app.engines.routine_planner import default_mumbai_family, generate_clean_air_action_plan
from app.rag.assistant import answer_clean_air_question
from app.rag.retriever import MIN_RELEVANCE_SCORE, ScientificRetriever, normalize_rag_text
from app.schemas import (
    AirQualityOverview,
    BudgetTier,
    DataSourceTier,
    FreshnessStatus,
    HouseholdProfile,
    MLForecastSummary,
    PollutantSet,
    StationMetadata,
    WeatherSnapshot,
)


def _make_aq(
    *,
    pm25: float | None = 95.0,
    is_ground: bool = True,
    freshness: FreshnessStatus = FreshnessStatus.LIVE,
    model_name: str = "v2.0.0 XGBoost (delta, +1h MAE 1.58 ug/m3)",
    last_ts: str | None = "2026-11-28T01:30:00+05:30",
) -> AirQualityOverview:
    return AirQualityOverview(
        city_id="mumbai",
        city_name="Mumbai",
        state="Maharashtra",
        source_tier=DataSourceTier.GROUND_STATION if is_ground else DataSourceTier.CAMS_MODEL,
        freshness=freshness,
        is_ground_measured=is_ground,
        last_measured_ist=last_ts,
        station=StationMetadata(station_name="Bandra" if is_ground else "Mumbai CAMS Grid", provider="OpenAQ" if is_ground else "Open-Meteo CAMS"),
        pollutants=PollutantSet(pm25=pm25, pm10=130.0 if pm25 is not None else None, no2=38.0 if pm25 is not None else None),
        naqi=210 if pm25 and pm25 >= 90 else (None if pm25 is None else 80),
        naqi_category="Poor" if pm25 and pm25 >= 90 else ("Unavailable" if pm25 is None else "Satisfactory"),
        naqi_validity_note="Test fixture",
        weather=WeatherSnapshot(wind_speed_kmh=6.0, inversion_risk="moderate"),
        ml_forecast=MLForecastSummary(
            horizon_1h_pm25=88.0 if pm25 is not None else None,
            horizon_6h_pm25=76.0 if pm25 is not None else None,
            horizon_24h_pm25=None,
            model_name=model_name,
        ),
    )


@contextmanager
def _clean_local_cache():
    cache_mod._LOCAL_EXPIRY.clear()
    cache_mod._L1_CACHE.clear()
    cache_mod._L2_FALLBACK.clear()
    with patch.object(cache_mod, "_get_redis", return_value=None):
        try:
            yield
        finally:
            cache_mod._LOCAL_EXPIRY.clear()
            cache_mod._L1_CACHE.clear()
            cache_mod._L2_FALLBACK.clear()


# ---------------------------------------------------------------------------
# 1. Retrieval Correctness (Tests 1-8)
# ---------------------------------------------------------------------------

def test_retrieval_relevance_empty_irrelevant_duplicates_metadata_and_determinism():
    r = ScientificRetriever()

    # 1. Relevant query ranks indoor cooking doc above unrelated docs
    res_cooking = r.retrieve("Should I open windows while cooking LPG with high PM2.5?", top_k=3)
    assert res_cooking["retrieval_status"] == "matched"
    assert len(res_cooking["docs"]) >= 1
    assert any("indoor" in d["topic"] for d in res_cooking["docs"])
    assert all(d["relevance_score"] >= MIN_RELEVANCE_SCORE for d in res_cooking["docs"])

    # 2. Empty & very short queries handled safely
    for empty_q in ("", "   ", "a", "???"):
        res_empty = r.retrieve(empty_q)
        assert res_empty["retrieval_status"] == "empty_query"
        assert res_empty["docs"] == []

    # 3 & 7. Irrelevant query fails relevance threshold (no fabricated evidence returned)
    res_irrel = r.retrieve("How do I bake a chocolate truffle cake in a microwave oven?")
    assert res_irrel["retrieval_status"] == "insufficient_evidence"
    assert res_irrel["docs"] == []

    # 6. Equivalent normalized queries produce identical deterministic outputs
    q1 = r.retrieve("PM2.5 µg/m³ indoor LPG cooking!")
    q2 = r.retrieve("  pm 2.5   ug/m3  indoor lpg cooking! ")
    assert [d["document_id"] for d in q1["docs"]] == [d["document_id"] for d in q2["docs"]]
    assert q1["normalized_query"] == normalize_rag_text("PM2.5 ug/m3 indoor LPG cooking!")

    # 4, 5 & 8. Custom corpus with duplicate content & missing metadata never crashes or repeats duplicates
    custom = ScientificRetriever(
        docs=[
            {
                "document_id": "dup_1",
                "title": "N95 Filtration Guide",
                "source": "WHO",
                "year": 2024,
                "url": "https://www.who.int/example",
                "content": "Well fitted N95 respirators filter fine PM2.5 particles effectively during severe smog.",
            },
            {
                "document_id": "dup_2",
                "title": "N95 Filtration Guide",
                "source": "WHO Copy",
                "year": 2024,
                "content": "Well fitted N95 respirators filter fine PM2.5 particles effectively during severe smog.",
            },
            {
                "title": "Minimal Metadata Entry",
                # missing document_id, source, year, url, document_type
                "year": "not-a-year",
                "content": "N95 mask peripheral seal matters when PM2.5 spikes outdoors.",
            },
        ]
    )
    res_custom = custom.retrieve("N95 PM2.5 mask seal", top_k=5)
    assert res_custom["retrieval_status"] == "matched"
    doc_ids = [d["document_id"] for d in res_custom["docs"]]
    assert "dup_2" not in doc_ids
    assert len(doc_ids) == 2
    dup1_doc = [d for d in res_custom["docs"] if d["document_id"] == "dup_1"][0]
    assert dup1_doc["url"] == "https://www.who.int/example"
    missing_meta_doc = [d for d in res_custom["docs"] if d["title"] == "Minimal Metadata Entry"][0]
    assert missing_meta_doc["year"] is None
    assert missing_meta_doc["url"] is None


# ---------------------------------------------------------------------------
# 2. Grounding, Citation Integrity & Live Data Provenance (Tests 9-15)
# ---------------------------------------------------------------------------

def test_llm_citation_and_provenance_validation_rejects_hallucinations():
    async def _run():
        with _clean_local_cache():
            aq = _make_aq(pm25=110.0, is_ground=False, freshness=FreshnessStatus.FORECAST, model_name="anchored_cams_meteorology_baseline")
            prof = default_mumbai_family()
            plan = generate_clean_air_action_plan(aq, prof, measured_indoor_pm25=None)

            # Unsupported citation + fabricated URL + contradicting ML claim must be rejected -> deterministic fallback
            bad_outputs = [
                "According to [NASA 2025], PM2.5 is safe. See https://fake-url.example.com/air.",
                "Our Trained ML Forecast XGBoost predicted 40 ug/m3, per [MoEFCC 2024].",
                "Your indoor sensor measured 65 ug/m3 inside your bedroom [WHO 2024].",
            ]
            for idx, bad_txt in enumerate(bad_outputs):
                with patch("app.rag.assistant.get_settings") as mock_cfg, patch(
                    "app.rag.assistant._call_gemini_sync", return_value=bad_txt
                ):
                    mock_cfg.return_value.gemini_api_key = "secret-test-key"
                    mock_cfg.return_value.gemini_model = "gemini-2.5-flash"
                    mock_cfg.return_value.gemini_timeout_seconds = 5.0
                    res = await answer_clean_air_question(f"Should I open windows when cooking #{idx}?", aq, plan, prof)
                assert res.used_gemini is False
                assert res.answer_source == "deterministic"
                assert "NASA" not in res.answer
                assert "fake-url.example.com" not in res.answer
                assert "https://" not in res.answer
                assert any(c.url is None for c in res.citations)

    asyncio.run(_run())


def test_insufficient_evidence_and_provenance_disclosures():
    async def _run():
        with _clean_local_cache():
            aq = _make_aq(pm25=85.0, is_ground=False, freshness=FreshnessStatus.FORECAST, model_name="anchored_cams_meteorology_baseline")
            prof = default_mumbai_family()
            plan = generate_clean_air_action_plan(aq, prof, measured_indoor_pm25=None)

            with patch("app.rag.assistant.get_settings") as mock_cfg, patch(
                "app.rag.assistant._call_gemini_sync"
            ) as mock_gemini:
                mock_cfg.return_value.gemini_api_key = "secret-key"
                res_irrel = await answer_clean_air_question("Tell me about baking sourdough bread", aq, plan, prof)

            # LLM must NOT even receive unrelated retrieval context or fabricate citations on insufficient evidence
            assert mock_gemini.call_count == 0
            assert res_irrel.retrieval_status == "insufficient_evidence"
            assert res_irrel.answer_source == "limitation"
            assert res_irrel.citations == []
            assert any("relevance threshold" in lim.lower() for lim in res_irrel.limitations)

            # Live provenance checks: CAMS not station telemetry, ODE not sensor, route scoring unavailable
            with patch("app.rag.assistant.get_settings") as mock_cfg:
                mock_cfg.return_value.gemini_api_key = ""
                res_route = await answer_clean_air_question("Which road commute route has lower PM2.5 exposure?", aq, plan, prof)
            assert "Open-Meteo CAMS modelled data" in " ".join(res_route.limitations)
            assert "not a physical indoor sensor measurement" in " ".join(res_route.limitations)
            assert "route" in res_route.answer.lower()
            assert "unavailable" in res_route.answer.lower()
            assert "~25" not in res_route.answer

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 3. Gemini Provider Reliability & Secret Safety (Tests 16-22)
# ---------------------------------------------------------------------------

def test_gemini_timeout_rate_limit_empty_and_error_fall_back_safely_without_leaking_secrets(caplog):
    async def _run():
        with _clean_local_cache():
            aq = _make_aq(pm25=90.0, is_ground=True, freshness=FreshnessStatus.LIVE)
            prof = default_mumbai_family()
            plan = generate_clean_air_action_plan(aq, prof)
            secret = "AIzaSySecretKeyDoNotLeak12345"

            # 16. Missing Gemini key -> deterministic fallback
            with patch("app.rag.assistant.get_settings") as mock_cfg:
                mock_cfg.return_value.gemini_api_key = ""
                res_nokey = await answer_clean_air_question("Should I wear an N95 mask?", aq, plan, prof)
            assert res_nokey.used_gemini is False
            assert res_nokey.answer_source == "deterministic"
            assert len(res_nokey.citations) >= 1

            # 17. Timeout
            def _slow(*_args):
                time.sleep(0.25)
                return "late"

            with caplog.at_level(logging.WARNING), patch("app.rag.assistant.get_settings") as mock_cfg, patch(
                "app.rag.assistant._call_gemini_sync", side_effect=_slow
            ):
                mock_cfg.return_value.gemini_api_key = secret
                mock_cfg.return_value.gemini_model = "gemini-2.5-flash"
                mock_cfg.return_value.gemini_timeout_seconds = 0.05
                res_to = await answer_clean_air_question("Should I open windows while cooking?", aq, plan, prof)
            assert res_to.used_gemini is False
            assert any("timed out" in lim.lower() for lim in res_to.limitations)

            # 18 & 21. Rate limit & generic exception never leak secret or traceback
            for exc_obj in (RuntimeError(f"429 ResourceExhausted key={secret}"), ValueError(f"Internal boom {secret}")):
                with caplog.at_level(logging.WARNING), patch("app.rag.assistant.get_settings") as mock_cfg, patch(
                    "app.rag.assistant._call_gemini_sync", side_effect=exc_obj
                ):
                    mock_cfg.return_value.gemini_api_key = secret
                    mock_cfg.return_value.gemini_model = "gemini-2.5-flash"
                    mock_cfg.return_value.gemini_timeout_seconds = 5.0
                    res_err = await answer_clean_air_question("How can DIY box fan filter help?", aq, plan, prof)
                assert res_err.used_gemini is False
                assert secret not in res_err.answer
                assert "traceback" not in res_err.answer.lower()
            assert secret not in caplog.text

            # 19 & 20. Empty & malformed response
            for bad in ("", '{"error": "bad gateway"}'):
                with patch("app.rag.assistant.get_settings") as mock_cfg, patch(
                    "app.rag.assistant._call_gemini_sync", return_value=bad
                ):
                    mock_cfg.return_value.gemini_api_key = secret
                    mock_cfg.return_value.gemini_model = "gemini-2.5-flash"
                    mock_cfg.return_value.gemini_timeout_seconds = 5.0
                    res_bad = await answer_clean_air_question("How can DIY box fan filter help?", aq, plan, prof)
                assert res_bad.used_gemini is False
                assert res_bad.answer_source == "deterministic"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 4. Cache Correctness, User Isolation, Expiry & Index Invalidation (Tests 23-30)
# ---------------------------------------------------------------------------

def test_cache_isolation_expiry_failure_exclusion_and_index_invalidation():
    async def _run():
        with _clean_local_cache():
            aq_xgb = _make_aq(pm25=95.0, model_name="v2.0.0 XGBoost")
            aq_fb = _make_aq(pm25=95.0, model_name="anchored_cams_meteorology_baseline")
            prof_a = default_mumbai_family().model_copy(update={"profile_id": "user_a", "has_air_purifier": False})
            prof_b = default_mumbai_family().model_copy(update={"profile_id": "user_b", "has_air_purifier": True, "budget_tier": BudgetTier.HIGH})
            plan_a = generate_clean_air_action_plan(aq_xgb, prof_a)
            plan_b = generate_clean_air_action_plan(aq_xgb, prof_b)

            # 23. Equivalent repeat request hits cache
            with patch("app.rag.assistant.get_settings") as mock_cfg:
                mock_cfg.return_value.gemini_api_key = ""
                r1 = await answer_clean_air_question("Should I open windows while cooking?", aq_xgb, plan_a, prof_a, authenticated_user_id="user_a")
                r2 = await answer_clean_air_question("  should i open windows while cooking? ", aq_xgb, plan_a, prof_a, authenticated_user_id="user_a")
            assert r1.cache_status == "miss"
            assert r2.cache_status == "hit"

            # 24 & 25. Different authenticated users / profiles NEVER hit each other's cache
            with patch("app.rag.assistant.get_settings") as mock_cfg:
                mock_cfg.return_value.gemini_api_key = ""
                r_b = await answer_clean_air_question("Should I open windows while cooking?", aq_xgb, plan_b, prof_b, authenticated_user_id="user_b")
                r_same_prof_other_user = await answer_clean_air_question("Should I open windows while cooking?", aq_xgb, plan_a, prof_a, authenticated_user_id="user_c")
            assert r_b.cache_status == "miss"
            assert r_same_prof_other_user.cache_status == "miss"

            # 26. Different forecast model identity produces distinct cache entry
            plan_fb = generate_clean_air_action_plan(aq_fb, prof_a)
            with patch("app.rag.assistant.get_settings") as mock_cfg:
                mock_cfg.return_value.gemini_api_key = ""
                r_fb = await answer_clean_air_question("Should I open windows while cooking?", aq_fb, plan_fb, prof_a, authenticated_user_id="user_a")
            assert r_fb.cache_status == "miss"
            assert "NOT a trained ML prediction" in r_fb.answer

            # 27 & 30. Knowledge index version change invalidates cached entry cleanly
            fake_retriever_v2 = ScientificRetriever(
                docs=[
                    {
                        "document_id": "updated_doc",
                        "title": "Updated Cooking & Window Guide",
                        "source": "WHO",
                        "year": 2025,
                        "topic": "indoor_air_quality",
                        "content": "Open windows only during clean hours when cooking indoors.",
                    }
                ]
            )
            with patch("app.rag.assistant.get_retriever", return_value=fake_retriever_v2), patch(
                "app.rag.assistant.get_settings"
            ) as mock_cfg:
                mock_cfg.return_value.gemini_api_key = ""
                r_v2 = await answer_clean_air_question("Should I open windows while cooking?", aq_xgb, plan_a, prof_a, authenticated_user_id="user_a")
            assert r_v2.cache_status == "miss"
            assert r_v2.citations[0].document_id == "updated_doc"

            # 28. Per-entry TTL expiration works in cache.py (expired entry not served)
            await cache_mod.cache_set("test:short_ttl", "val1", ttl_seconds=1)
            assert await cache_mod.cache_get("test:short_ttl") == "val1"
            time.sleep(1.1)
            assert await cache_mod.cache_get("test:short_ttl") is None

            # 29. Transient Gemini provider error is NOT cached as a successful answer
            calls = {"n": 0}

            def _flaky_then_ok(*_args):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("temporary outage")
                return "Grounded WHO recommendation citing [WHO (2024)]."

            with patch("app.rag.assistant.get_settings") as mock_cfg, patch(
                "app.rag.assistant._call_gemini_sync", side_effect=_flaky_then_ok
            ):
                mock_cfg.return_value.gemini_api_key = "dummy-key"
                mock_cfg.return_value.gemini_model = "gemini-2.5-flash"
                mock_cfg.return_value.gemini_timeout_seconds = 5.0
                r_fail = await answer_clean_air_question("What mask works for PM2.5?", aq_xgb, plan_a, prof_a, authenticated_user_id="user_a")
                r_ok = await answer_clean_air_question("What mask works for PM2.5?", aq_xgb, plan_a, prof_a, authenticated_user_id="user_a")
            assert r_fail.used_gemini is False
            assert r_fail.cache_status == "bypassed"
            assert r_ok.used_gemini is True
            assert calls["n"] == 2

    asyncio.run(_run())


def test_chat_endpoint_isolates_authenticated_users_and_ignores_spoofed_profile_id(tmp_path):
    rl_mod._LOCAL_COUNTERS.clear()
    db_file = tmp_path / "test_wp10_chat.db"
    import app.db.database as db_mod

    orig_engine = db_mod._ENGINE
    orig_session = db_mod._SessionLocal
    db_mod._ENGINE = None
    db_mod._SessionLocal = None

    try:
        with patch.object(db_mod, "get_settings") as mock_db_cfg:
            mock_db_cfg.return_value = type("_Cfg", (), {"database_url": f"sqlite:///{db_file.as_posix()}"})()
            db_mod.init_db()
            with _clean_local_cache():
                c_a = TestClient(main_mod.app)
                reg_a = c_a.post(
                    "/api/auth/register",
                    json={"email": "wp10a@example.com", "password": "StrongPassword123!"},
                )
                assert reg_a.status_code == 200
                uid_a = reg_a.json()["user"]["user_id"]
                db_mod.save_iot_reading(uid_a, pm25=142.0)

                c_b = TestClient(main_mod.app)
                reg_b = c_b.post(
                    "/api/auth/register",
                    json={"email": "wp10b@example.com", "password": "StrongPassword123!"},
                )
                assert reg_b.status_code == 200

                aq_live = _make_aq(pm25=95.0, is_ground=True)

                async def _fake_resolve(*_args, **_kwargs):
                    return aq_live

                with patch("app.main._resolve_aq", side_effect=_fake_resolve), patch(
                    "app.rag.assistant.get_settings"
                ) as mock_rag_cfg:
                    mock_rag_cfg.return_value.gemini_api_key = ""
                    # User A gets their own IoT sensor baseline
                    r_a = c_a.post("/api/chat", json={"city_id": "mumbai", "question": "Should I open my windows?"})
                    assert r_a.status_code == 200
                    assert "142.0" in r_a.json()["answer"]

                    # User B spoofing profile_id=uid_a in request body MUST NOT see User A's IoT reading or cache
                    spoof_prof = default_mumbai_family().model_copy(update={"profile_id": uid_a}).model_dump()
                    r_b = c_b.post(
                        "/api/chat",
                        json={"city_id": "mumbai", "question": "Should I open my windows?", "profile": spoof_prof},
                    )
                    assert r_b.status_code == 200
                    assert "142.0" not in r_b.json()["answer"]
                    assert r_b.json()["cache_status"] == "miss"
    finally:
        if db_mod._ENGINE is not None:
            db_mod._ENGINE.dispose()
        db_mod._ENGINE = orig_engine
        db_mod._SessionLocal = orig_session


def test_redis_cooldown_recovery_instead_of_permanent_latch(monkeypatch):
    class _FakeRedis:
        def __init__(self, should_fail: bool):
            self.should_fail = should_fail

        async def ping(self):
            if self.should_fail:
                raise ConnectionError("transient timeout")
            return True

    attempts = {"count": 0}
    now = {"t": 100.0}

    def _fake_from_url(*_args, **_kwargs):
        attempts["count"] += 1
        return _FakeRedis(should_fail=(attempts["count"] == 1))

    monkeypatch.setattr(cache_mod, "_REDIS_CLIENT", None)
    monkeypatch.setattr(cache_mod, "_REDIS_COOLDOWN_UNTIL", 0.0)
    monkeypatch.setattr(cache_mod.time, "monotonic", lambda: now["t"])
    monkeypatch.setattr(cache_mod, "get_settings", lambda: type("_Cfg", (), {"redis_url": "redis://fake:6379/0"})())

    with patch("redis.asyncio.from_url", side_effect=_fake_from_url):
        # First attempt fails -> enters 30s cooldown, reports fallback
        assert asyncio.run(cache_mod.cache_status()) == "l1_memory_ttl"
        assert attempts["count"] == 1

        # Inside cooldown window -> skips reconnect attempt
        now["t"] = 110.0
        assert asyncio.run(cache_mod.cache_status()) == "l1_memory_ttl"
        assert attempts["count"] == 1

        # After cooldown expires -> automatically reconnects and restores L2 Redis
        now["t"] = 135.0
        assert asyncio.run(cache_mod.cache_status()) == "l1_memory+l2_redis"
        assert attempts["count"] == 2
