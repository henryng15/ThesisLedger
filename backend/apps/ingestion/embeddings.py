"""Embedding generation using Ollama.

Generates vector embeddings for text using the nomic-embed-text model
running on Ollama. Embeddings are stored in pgvector for similarity search.
"""

import logging
from typing import Optional

import httpx
from django.conf import settings

from apps.core.ollama import ollama_headers

logger = logging.getLogger(__name__)

# Connection timeout for Ollama
TIMEOUT = httpx.Timeout(60.0, connect=10.0)


def get_embedding(text: str, model: Optional[str] = None, *, prefix: str = "") -> list[float]:
    """Get an embedding vector for one text.

    Args:
        text: Text to embed
        model: Model name (defaults to settings.OLLAMA_EMBED_MODEL)
        prefix: Task prefix; see embed_texts

    Returns:
        List of floats representing the embedding
    """
    return embed_texts([text], model, prefix=prefix)[0]


def embed_texts(
    texts: list[str],
    model: Optional[str] = None,
    *,
    prefix: str = "",
    batch_size: Optional[int] = None,
) -> list[list[float]]:
    """Embed many texts, batched through Ollama's /api/embed.

    One request per text is latency-bound rather than compute-bound, which
    matters most when Ollama is on a rented GPU: the round trip then costs more
    than the forward pass. /api/embed takes a list.

    Args:
        prefix: prepended to every text. nomic-embed-text is trained with
            "search_document: " on indexed text and "search_query: " on
            queries and does not add them itself; omitting them costs retrieval
            quality. Callers pass DOCUMENT_PREFIX or QUERY_PREFIX.

    Raises:
        httpx.HTTPError on transport failures, ValueError on a malformed reply.
        Nothing is substituted for a failed embedding: a placeholder vector
        would sit in the index looking like a real one.
    """
    if not texts:
        return []
    model = model or settings.OLLAMA_EMBED_MODEL
    size = batch_size or settings.EMBED_BATCH_SIZE
    url = f"{settings.OLLAMA_URL}/api/embed"
    out: list[list[float]] = []

    for start in range(0, len(texts), size):
        batch = [prefix + t for t in texts[start:start + size]]
        response = httpx.post(
            url,
            json={"model": model, "input": batch},
            headers=ollama_headers(),
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        vectors = response.json().get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(batch):
            raise ValueError(f"Invalid embedding response for {len(batch)} inputs: {str(vectors)[:200]}")
        out.extend(vectors)
    return out


def embed_chunks_batch(texts: list[str], model: Optional[str] = None) -> list[list[float]]:
    """Embed chunk texts for indexing (document prefix)."""
    return embed_texts(texts, model, prefix=settings.EMBED_DOCUMENT_PREFIX)


def embed_all_chunks(batch_size: Optional[int] = None) -> int:
    """Embed every chunk that has no embedding yet.

    Returns:
        Number of chunks embedded
    """
    from apps.ledger.models import Chunk

    pending = Chunk.objects.filter(embedding__isnull=True).order_by("id")
    total = pending.count()
    if total == 0:
        logger.info("No chunks to embed")
        return 0

    size = batch_size or settings.EMBED_BATCH_SIZE
    logger.info(f"Embedding {total} chunks in batches of {size}...")
    embedded = 0
    ids = list(pending.values_list("id", flat=True))

    for start in range(0, len(ids), size):
        batch_ids = ids[start:start + size]
        rows = list(Chunk.objects.filter(id__in=batch_ids).values_list("id", "text"))
        vectors = embed_texts([text for _, text in rows], prefix=settings.EMBED_DOCUMENT_PREFIX)
        for (chunk_id, _), vector in zip(rows, vectors):
            Chunk.objects.filter(id=chunk_id).update(embedding=vector)
        embedded += len(rows)
        logger.info(f"Embedded {embedded}/{total} chunks")

    logger.info(f"Finished embedding {embedded} chunks")
    return embedded


def check_ollama_connection() -> bool:
    """Check if Ollama is reachable and model is available."""
    try:
        response = httpx.get(
            f"{settings.OLLAMA_URL}/api/tags",
            headers=ollama_headers(),
            timeout=5.0,
        )
        response.raise_for_status()

        data = response.json()
        models = [m["name"] for m in data.get("models", [])]

        embed_model = settings.OLLAMA_EMBED_MODEL
        if embed_model not in models and f"{embed_model}:latest" not in models:
            logger.warning(f"Embedding model {embed_model} not found in Ollama")
            return False

        return True

    except Exception as e:
        logger.warning(f"Ollama connection check failed: {e}")
        return False
