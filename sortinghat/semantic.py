from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Sequence

import numpy as np
from sentence_transformers import SentenceTransformer

from sortinghat.paths import config_path

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

SEMANTIC_LABELS: Sequence[str] = (
    "Work",
    "Study",
    "Personal",
    "Finance",
    "Project",
    "Research",
    "Resume",
)


def _load_defaults() -> dict:
    import json

    path = config_path("defaults.json")
    if not path.is_file():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


@lru_cache(maxsize=1)
def _load_embedding_model(model_name: str | None = None) -> SentenceTransformer:
    defaults = _load_defaults()
    name = model_name or defaults.get("semantic_model", DEFAULT_MODEL)
    logger.info("Loading sentence-transformer model: %s", name)
    return SentenceTransformer(name, device="cpu")


@lru_cache(maxsize=1)
def _label_embeddings(model_name: str) -> np.ndarray:
    model = _load_embedding_model(model_name)
    label_texts = [f"This text is about {label.lower()}." for label in SEMANTIC_LABELS]
    return model.encode(label_texts, convert_to_numpy=True, normalize_embeddings=True)


@dataclass
class SemanticPrediction:
    label: str
    confidence: float


class SemanticClassifier:
    """
    Offline semantic classifier using a small sentence-transformer on CPU.

    Swap `semantic_model` in config/defaults.json to try other compact models
    (e.g. all-MiniLM-L12-v2) without changing code.
    """

    def __init__(
        self,
        confidence_threshold: float | None = None,
        model_name: str | None = None,
    ) -> None:
        defaults = _load_defaults()
        self.confidence_threshold = confidence_threshold or float(
            defaults.get("confidence_threshold", 0.35)
        )
        self._model_name = model_name or defaults.get("semantic_model", DEFAULT_MODEL)
        self._model = _load_embedding_model(self._model_name)
        self._label_embeddings = _label_embeddings(self._model_name)

    def classify_batch(self, texts: List[str]) -> List[SemanticPrediction]:
        if not texts:
            return []

        logger.info("Running semantic classification on %d texts", len(texts))
        text_embeddings = self._model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            batch_size=16,
        )

        sims = np.matmul(text_embeddings, self._label_embeddings.T)
        predictions: List[SemanticPrediction] = []

        for i in range(sims.shape[0]):
            label_idx = int(np.argmax(sims[i]))
            score = float(sims[i, label_idx])
            label = SEMANTIC_LABELS[label_idx]
            if score < self.confidence_threshold:
                predictions.append(SemanticPrediction(label="", confidence=score))
            else:
                predictions.append(SemanticPrediction(label=label, confidence=score))

        return predictions
