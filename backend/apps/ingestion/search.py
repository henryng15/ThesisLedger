"""Chunk retrieval with pgvector similarity search.

Provides search_chunks_real() for finding relevant filing passages given a
query string, using cosine distance over embeddings.
"""

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from apps.ledger.models import Chunk

logger = logging.getLogger(__name__)


class RetrievalUnavailable(RuntimeError):
    """The query could not be embedded, so no ranked retrieval is possible.

    Raised instead of returning unranked chunks: a verdict reached over
    passages that were never matched to the claim looks exactly like a real
    one, which is worse than no verdict at all.
    """


def search_chunks_real(
    company_id: str,
    query: str,
    k: int = 5,
) -> list["Chunk"]:
    """Vector similarity search using pgvector.

    Args:
        company_id: UUID of the company to search within
        query: Text to find similar chunks for
        k: Number of chunks to return

    Returns:
        Chunk objects ordered by relevance, each annotated with ``distance``

    Raises:
        RetrievalUnavailable: if the query embedding cannot be computed
    """
    from pgvector.django import CosineDistance

    from apps.ingestion.embeddings import get_embedding
    from apps.ledger.models import Chunk

    try:
        query_embedding = get_embedding(query)
    except Exception as e:
        raise RetrievalUnavailable(f"could not embed query: {e}") from e

    chunks = list(
        Chunk.objects
        .filter(filing__company_id=company_id)
        .exclude(embedding__isnull=True)
        .annotate(distance=CosineDistance("embedding", query_embedding))
        .select_related("filing")
        .order_by("distance")[:k]
    )

    if not chunks:
        logger.warning(f"No embedded chunks found for company {company_id}")
    else:
        logger.debug(f"Found {len(chunks)} chunks (first distance: {chunks[0].distance})")
    return chunks
