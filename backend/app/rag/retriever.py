"""Deterministic TF-IDF evidence retriever with normalization, deduplication, and relevance threshold."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

CORPUS_PATH = Path(__file__).resolve().parent / "knowledge_base" / "scientific_corpus.json"
MIN_RELEVANCE_SCORE = 0.05
NEAR_DUPLICATE_JACCARD_THRESHOLD = 0.85


def normalize_rag_text(text: object) -> str:
    """Consistently normalize query/document text while preserving air-quality & scientific terms."""
    if text is None or not isinstance(text, str):
        return ""
    s = unicodedata.normalize("NFKC", text).lower()
    # Fold micro sign variants and superscripts consistently after NFKC
    s = s.replace("µ", "u").replace("μ", "u").replace("³", "3").replace("₂", "2").replace("₃", "3")
    s = re.sub(r"\bug\s*/\s*m3\b", "ug_m3", s)
    s = re.sub(r"\bpm\s*2\.5\b", "pm25", s)
    s = re.sub(r"\bpm\s*10\b", "pm10", s)
    # Split slash-delimited compound terms (e.g., N95/FFP2, PM2.5/NO2) cleanly
    s = s.replace("/", " ")
    # Normalize common domain plurals without altering acronyms/symbols
    s = re.sub(r"\b(mask|window|filter|route|corridor|purifier|emitter|emission)s\b", r"\1", s)
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _token_set(norm_text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][a-z0-9_./-]*", norm_text))


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _sanitize_doc(raw: object, idx: int) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    content = str(raw.get("content") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not content and not title:
        return None

    doc_id = str(raw.get("document_id") or f"doc_{idx}").strip() or f"doc_{idx}"
    source = str(raw.get("source") or "Source metadata unavailable").strip() or "Source metadata unavailable"
    raw_year = raw.get("year")
    parsed_year: Optional[int] = None
    if raw_year is not None and not isinstance(raw_year, bool):
        try:
            y_int = int(raw_year)
            if 1900 <= y_int <= 2100:
                parsed_year = y_int
        except (TypeError, ValueError):
            parsed_year = None

    pub_date = raw.get("publication_date")
    pub_date_clean = str(pub_date).strip() if pub_date else None
    url_raw = raw.get("url")
    url_clean = str(url_raw).strip() if url_raw and str(url_raw).strip().startswith(("http://", "https://")) else None
    doc_type = raw.get("document_type") or raw.get("recommendation_type")
    doc_type_clean = str(doc_type).strip() if doc_type else None
    evidence_level = str(raw.get("evidence_level") or "Reference").strip() or "Reference"
    topic = str(raw.get("topic") or "general").strip() or "general"

    return {
        "document_id": doc_id,
        "title": title or doc_id,
        "source": source,
        "year": parsed_year,
        "publication_date": pub_date_clean,
        "url": url_clean,
        "document_type": doc_type_clean,
        "topic": topic,
        "evidence_level": evidence_level,
        "content": content,
    }


class ScientificRetriever:
    def __init__(self, docs: Optional[List[dict]] = None) -> None:
        raw_docs = docs if docs is not None else json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        seen_ids: set[str] = set()
        seen_tokens: List[set[str]] = []
        deduped_docs: List[dict] = []

        for idx, raw in enumerate(raw_docs or []):
            clean = _sanitize_doc(raw, idx)
            if clean is None:
                continue
            if clean["document_id"] in seen_ids:
                continue
            norm_content = normalize_rag_text(f"{clean['title']} {clean['content']}")
            toks = _token_set(norm_content)
            if any(_jaccard_similarity(toks, prev) >= NEAR_DUPLICATE_JACCARD_THRESHOLD for prev in seen_tokens):
                continue
            seen_ids.add(clean["document_id"])
            seen_tokens.append(toks)
            deduped_docs.append(clean)

        self.docs = deduped_docs
        corpus_fingerprint = json.dumps(
            [
                {
                    "document_id": d["document_id"],
                    "title": d["title"],
                    "source": d["source"],
                    "year": d["year"],
                    "content": d["content"],
                }
                for d in self.docs
            ],
            sort_keys=True,
        )
        self.index_version = hashlib.sha256(corpus_fingerprint.encode("utf-8")).hexdigest()[:16]

        if self.docs:
            corpus_texts = [
                normalize_rag_text(f"{d['title']} {d['topic']} {d['source']} {d['content']}")
                for d in self.docs
            ]
            self.vectorizer: Optional[TfidfVectorizer] = TfidfVectorizer(
                stop_words="english",
                ngram_range=(1, 2),
                token_pattern=r"(?u)\b[a-z0-9][a-z0-9_./-]*\b",
            )
            self.matrix = self.vectorizer.fit_transform(corpus_texts)
        else:
            self.vectorizer = None
            self.matrix = None

    def retrieve(
        self,
        query: object,
        top_k: int = 3,
        min_score: float = MIN_RELEVANCE_SCORE,
    ) -> Dict[str, object]:
        norm_q = normalize_rag_text(query)
        q_tokens = _token_set(norm_q)
        if not norm_q or not q_tokens or (len(norm_q) < 2):
            return {
                "retrieval_status": "empty_query",
                "docs": [],
                "index_version": self.index_version,
                "normalized_query": norm_q,
            }

        if not self.docs or self.vectorizer is None or self.matrix is None or top_k <= 0:
            return {
                "retrieval_status": "insufficient_evidence",
                "docs": [],
                "index_version": self.index_version,
                "normalized_query": norm_q,
            }

        q_vec = self.vectorizer.transform([norm_q])
        sims = cosine_similarity(q_vec, self.matrix).flatten()

        scored: List[Tuple[float, str, dict]] = []
        for idx, doc in enumerate(self.docs):
            base_sim = float(sims[idx])
            if base_sim <= 0.0:
                continue

            # Bounded domain boost: only reinforces positive TF-IDF overlap without rescuing irrelevant docs
            raw_boost = 0.0
            topic = doc["topic"]
            if q_tokens & {"window", "windows", "cook", "cooking", "lpg", "incense", "purifier", "indoor", "room"}:
                if "indoor" in topic:
                    raw_boost += 0.04
            if q_tokens & {"run", "jog", "exercise", "walk", "kids", "school", "mask", "n95", "ffp2", "asthma"}:
                if topic in ("health_exposure", "masks_exercise_indoor"):
                    raw_boost += 0.04
            if q_tokens & {"route", "commute", "metro", "bus", "car", "traffic", "co2", "co2e"}:
                if topic in ("routing_commute", "emissions_impact"):
                    raw_boost += 0.04

            bounded_boost = min(raw_boost, 0.35 * base_sim)
            final_score = base_sim + bounded_boost
            if final_score >= min_score:
                scored.append((final_score, doc["document_id"], doc))

        # Deterministic tie-breaking by score DESC then document_id ASC
        scored.sort(key=lambda item: (-item[0], item[1]))
        selected: List[dict] = []
        seen_returned_ids: set[str] = set()
        for score, doc_id, doc in scored:
            if doc_id in seen_returned_ids:
                continue
            seen_returned_ids.add(doc_id)
            copy_doc = dict(doc)
            copy_doc["relevance_score"] = round(score, 4)
            excerpt_txt = copy_doc["content"][:240].strip()
            if len(copy_doc["content"]) > 240:
                excerpt_txt += "..."
            copy_doc["excerpt"] = excerpt_txt
            selected.append(copy_doc)
            if len(selected) >= top_k:
                break

        status = "matched" if selected else "insufficient_evidence"
        return {
            "retrieval_status": status,
            "docs": selected,
            "index_version": self.index_version,
            "normalized_query": norm_q,
        }

    def search(self, query: str, top_k: int = 3) -> List[dict]:
        return list(self.retrieve(query, top_k=top_k)["docs"])


_RETRIEVER: ScientificRetriever | None = None


def get_retriever() -> ScientificRetriever:
    global _RETRIEVER
    if _RETRIEVER is None:
        _RETRIEVER = ScientificRetriever()
    return _RETRIEVER


def reset_retriever_cache() -> None:
    """Allow explicit re-indexing after knowledge corpus updates."""
    global _RETRIEVER
    _RETRIEVER = None
