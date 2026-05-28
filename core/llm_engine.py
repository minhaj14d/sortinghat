from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Sequence, Tuple

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)


SEMANTIC_LABELS: Sequence[str] = (
    "Work",
    "Study",
    "Personal",
    "Finance",
    "Project",
    "Research",
    "Resume",
)


@lru_cache(maxsize=1)
def _load_embedding_model() -> SentenceTransformer:
    """
    Load and cache a small CPU-friendly sentence-transformer model.

    This serves as the primary semantic classifier. A traditional LLM
    could be integrated here as well, but for reliability and speed on
    CPU-only Windows machines we rely on embeddings and cosine similarity.
    """
    model_name = "sentence-transformers/all-MiniLM-L6-v2"
    logger.info("Loading sentence-transformer model: %s", model_name)
    model = SentenceTransformer(model_name, device="cpu")
    return model


@lru_cache(maxsize=1)
def _label_embeddings() -> np.ndarray:
    model = _load_embedding_model()
    # Short natural descriptions help the model capture the category
    label_texts = [f"This text is about {label.lower()}." for label in SEMANTIC_LABELS]
    embeddings = model.encode(label_texts, convert_to_numpy=True, normalize_embeddings=True)
    return embeddings


@dataclass
class SemanticPrediction:
    label: str
    confidence: float


class SemanticClassifier:
    """
    Offline semantic classifier using sentence-transformer embeddings.

    If you wish to experiment with a tiny quantized LLM (e.g. TinyLlama
    or DistilGPT2), you can extend this class to first try an LLM-based
    classification with a prompt such as:

        \"Classify the following text into one of these categories:
        Work, Study, Personal, Finance, Project, Research, Resume.\"

    and fall back to this embedding-based classifier when the model is
    too large or unavailable on the current machine.
    """

    def __init__(self, confidence_threshold: float = 0.35) -> None:
        self.confidence_threshold = confidence_threshold
        self._model = _load_embedding_model()
        self._label_embeddings = _label_embeddings()

    def classify_batch(self, texts: List[str]) -> List[SemanticPrediction]:
        if not texts:
            return []

        logger.info("Running semantic classification on %d texts", len(texts))
        text_embeddings = self._model.encode(
            texts, convert_to_numpy=True, normalize_embeddings=True, batch_size=16
        )

        # Cosine similarity since vectors are normalized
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

