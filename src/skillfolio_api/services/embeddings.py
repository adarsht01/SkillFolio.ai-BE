"""Local text embeddings backed by the all-mpnet-base-v2 sentence-transformer."""

from functools import lru_cache
from typing import Any

MODEL_NAME = "sentence-transformers/all-mpnet-base-v2"


@lru_cache(maxsize=1)
def _load_model() -> Any:
    """Load the CPU-capable model once, on the first embedding request."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Encode texts as normalized 768-dimensional vectors."""
    if not texts:
        return []
    vectors = _load_model().encode(
        texts,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return [vector.astype(float).tolist() for vector in vectors]
