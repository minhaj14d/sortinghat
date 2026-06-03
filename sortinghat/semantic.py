from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Sequence

from sortinghat.paths import config_path

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

DEFAULT_SEMANTIC_LABELS: Sequence[dict] = (
    {"name": "Work", "threshold": None},
    {"name": "Study", "threshold": None},
    {"name": "Personal", "threshold": None},
    {"name": "Finance", "threshold": None},
    {"name": "Project", "threshold": None},
    {"name": "Research", "threshold": None},
    {"name": "Resume", "threshold": None},
)


def _load_defaults() -> dict:
    path = config_path("defaults.json")
    if not path.is_file():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def load_semantic_label_config() -> tuple[list[str], list[float | None], float]:
    """Load label names and per-label thresholds from defaults.json."""
    defaults = _load_defaults()
    global_threshold = float(defaults.get("confidence_threshold", 0.35))
    raw = defaults.get("semantic_labels", DEFAULT_SEMANTIC_LABELS)

    names: list[str] = []
    thresholds: list[float | None] = []
    for entry in raw:
        if isinstance(entry, str):
            names.append(entry)
            thresholds.append(None)
        elif isinstance(entry, dict) and "name" in entry:
            names.append(str(entry["name"]))
            t = entry.get("threshold")
            thresholds.append(float(t) if t is not None else None)
    if not names:
        names = [str(e["name"]) for e in DEFAULT_SEMANTIC_LABELS]
        thresholds = [None] * len(names)
    return names, thresholds, global_threshold


@lru_cache(maxsize=1)
def _load_embedding_model(model_name: str) -> object:
    from sentence_transformers import SentenceTransformer

    logger.info("Loading sentence-transformer model: %s", model_name)
    return SentenceTransformer(model_name, device="cpu")


@lru_cache(maxsize=4)
def _label_embeddings(model_name: str, labels_key: str) -> object:

    labels = labels_key.split("\n")
    model = _load_embedding_model(model_name)
    label_texts = [f"This text is about {label.lower()}." for label in labels]
    return model.encode(label_texts, convert_to_numpy=True, normalize_embeddings=True)


@dataclass
class SemanticPrediction:
    label: str
    confidence: float


class SemanticClassifier:
    """
    Offline semantic classifier using a small sentence-transformer on CPU.
    Labels and thresholds are config-driven via defaults.json.
    """

    def __init__(
        self,
        confidence_threshold: float | None = None,
        model_name: str | None = None,
    ) -> None:
        defaults = _load_defaults()
        self._label_names, self._label_thresholds, default_threshold = load_semantic_label_config()
        self.confidence_threshold = confidence_threshold or default_threshold
        self._model_name = model_name or defaults.get("semantic_model", DEFAULT_MODEL)
        self._labels_key = "\n".join(self._label_names)
        self._model = _load_embedding_model(self._model_name)
        self._label_embeddings = _label_embeddings(self._model_name, self._labels_key)

    def classify_batch(self, texts: List[str]) -> List[SemanticPrediction]:
        import numpy as np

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
            label = self._label_names[label_idx]
            threshold = self._label_thresholds[label_idx]
            cutoff = threshold if threshold is not None else self.confidence_threshold
            if score < cutoff:
                predictions.append(SemanticPrediction(label="", confidence=score))
            else:
                predictions.append(SemanticPrediction(label=label, confidence=score))

        return predictions
