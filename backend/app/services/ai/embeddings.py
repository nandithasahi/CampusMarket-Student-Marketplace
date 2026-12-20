from abc import ABC, abstractmethod
import math

from app.core.config import get_settings


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class EmbeddingProvider(ABC):
    """Interface for text embedding models (all-MiniLM-L6-v2)."""

    enabled: bool = False

    @abstractmethod
    def embed(self, text: str) -> list[float] | None:
        """Return an embedding vector or None if disabled."""


class DisabledEmbeddingProvider(EmbeddingProvider):
    """No-op provider used when embeddings are switched off."""

    enabled = False

    def embed(self, text: str) -> list[float] | None:
        return None


class SentenceTransformerProvider(EmbeddingProvider):
    """Lazy-loaded sentence-transformers provider (default: all-MiniLM-L6-v2, 384-d)."""

    enabled = True

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # optional dep

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed(self, text: str) -> list[float] | None:
        model = self._load()
        vec = model.encode(text, normalize_embeddings=True)
        return [float(x) for x in vec]


def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    if settings.embeddings_enabled:
        return SentenceTransformerProvider(model_name=settings.embedding_model_name)
    return DisabledEmbeddingProvider()
