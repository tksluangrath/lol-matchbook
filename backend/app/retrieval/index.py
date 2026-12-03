"""Local sentence-transformers embeddings over Data Dragon champion kit text (no numeric stats)."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

import numpy as np
from sentence_transformers import SentenceTransformer

# Small (~90MB) local model.
DEFAULT_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

# Data Dragon ability text has its own tags (<font>, <status>, <scaleAP>, <br>, ...); strip them all.
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_markup(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text))


def champion_text(champ_data: dict) -> str:
    """Name, blurb, passive and spells of one Data Dragon champion as plain text, markup stripped."""
    parts = [champ_data["name"], champ_data.get("blurb", "")]
    passive = champ_data.get("passive")
    if passive:
        parts.append(f"{passive.get('name', '')}: {passive.get('description', '')}")
    for spell in champ_data.get("spells", []):
        parts.append(f"{spell.get('name', '')}: {spell.get('description', '')}")
    return "\n".join(_strip_markup(p) for p in parts if p)


@dataclass
class IndexEntry:
    champion: str
    text: str
    embedding: np.ndarray


class RetrievalIndex:
    """In-memory embedding index over champion kit text."""

    def __init__(self, model_name: str = DEFAULT_MODEL_NAME):
        self._model = SentenceTransformer(model_name)
        self._entries: list[IndexEntry] = []

    def build(self, champion_data: dict[str, dict]) -> None:
        """champion_data: {champ_key: champ_data}, as returned by
        app.data_pipeline.data_dragon.fetch_champion_data."""
        champs = list(champion_data.values())
        texts = [champion_text(c) for c in champs]
        embeddings = self._model.encode(texts, normalize_embeddings=True)
        self._entries = [
            IndexEntry(champion=c["name"], text=t, embedding=np.asarray(e))
            for c, t, e in zip(champs, texts, embeddings)
        ]

    def query(self, text: str, k: int = 1) -> list[tuple[str, float]]:
        """Top-k (champion, cosine similarity), nearest first. Embeddings are normalized, so dot = cosine."""
        if not self._entries:
            raise RuntimeError("Index is empty -- call build() first")
        q = np.asarray(self._model.encode([text], normalize_embeddings=True)[0])
        sims = [(e.champion, float(np.dot(q, e.embedding))) for e in self._entries]
        sims.sort(key=lambda pair: pair[1], reverse=True)
        return sims[:k]
