"""Evidence retriever over curated WHO, CPCB, CEEW, IPCC, and peer-reviewed chunks."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

CORPUS_PATH = Path(__file__).resolve().parent / "knowledge_base" / "scientific_corpus.json"


class ScientificRetriever:
    def __init__(self) -> None:
        self.docs = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        corpus_texts = [
            f"{d['title']} {d['topic']} {d['source']} {d['content']}" for d in self.docs
        ]
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self.matrix = self.vectorizer.fit_transform(corpus_texts)

    def search(self, query: str, top_k: int = 3) -> List[dict]:
        q_vec = self.vectorizer.transform([query])
        sims = cosine_similarity(q_vec, self.matrix).flatten()

        # Lightweight keyword boost for exact domain terms
        q_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
        scored: List[Tuple[float, dict]] = []
        for idx, doc in enumerate(self.docs):
            boost = 0.0
            if q_tokens & {"window", "windows", "cook", "cooking", "lpg", "incense", "purifier", "indoor", "room"}:
                if "indoor" in doc["topic"]:
                    boost += 0.15
            if q_tokens & {"run", "jog", "exercise", "walk", "kids", "school", "mask", "n95", "asthma"}:
                if doc["topic"] in ("health_exposure", "masks_exercise_indoor"):
                    boost += 0.15
            if q_tokens & {"route", "commute", "metro", "bus", "car", "traffic"}:
                if doc["topic"] in ("routing_commute", "emissions_impact"):
                    boost += 0.15
            scored.append((float(sims[idx]) + boost, doc))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [doc for _, doc in scored[:top_k]]


_RETRIEVER: ScientificRetriever | None = None


def get_retriever() -> ScientificRetriever:
    global _RETRIEVER
    if _RETRIEVER is None:
        _RETRIEVER = ScientificRetriever()
    return _RETRIEVER
