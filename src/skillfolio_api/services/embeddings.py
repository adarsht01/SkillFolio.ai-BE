"""Text embeddings from Jina's hosted embeddings API."""

from collections.abc import Iterator
from itertools import islice
from typing import Literal

import httpx

from skillfolio_api.core.config import get_settings

JINA_EMBEDDINGS_URL = "https://api.jina.ai/v1/embeddings"
JINA_EMBEDDINGS_MODEL = "jina-embeddings-v5-omni-small"
EMBEDDING_DIMENSIONS = 768
EMBEDDING_BATCH_SIZE = 64
EmbeddingTask = Literal["retrieval.query", "retrieval.passage"]


def _batches(values: list[str], batch_size: int) -> Iterator[list[str]]:
    iterator = iter(values)
    while batch := list(islice(iterator, batch_size)):
        yield batch


def embed_texts(
    texts: list[str], task: EmbeddingTask = "retrieval.passage"
) -> list[list[float]]:
    """Embed text batches with Jina and return normalized 768-dimensional vectors."""
    if not texts:
        return []

    api_key = get_settings().jina_embedding_api_key.strip()
    if not api_key:
        raise RuntimeError("JINA_EMBEDDEING_API_KEY is not configured")

    embeddings: list[list[float]] = []
    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        for batch in _batches(texts, EMBEDDING_BATCH_SIZE):
            response = client.post(
                JINA_EMBEDDINGS_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": JINA_EMBEDDINGS_MODEL,
                    "task": task,
                    "dimensions": EMBEDDING_DIMENSIONS,
                    "normalized": True,
                    "input": [{"text": text} for text in batch],
                },
            )
            response.raise_for_status()
            payload = response.json()
            data = payload.get("data")
            if not isinstance(data, list) or len(data) != len(batch):
                raise ValueError("Jina returned an unexpected number of embeddings")

            ordered = sorted(data, key=lambda item: item.get("index", -1))
            for item in ordered:
                vector = item.get("embedding")
                if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS:
                    raise ValueError(
                        f"Jina must return {EMBEDDING_DIMENSIONS}-dimensional embeddings"
                    )
                embeddings.append([float(value) for value in vector])

    return embeddings
