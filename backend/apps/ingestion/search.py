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
    from django.conf import settings
    from pgvector.django import CosineDistance

    from apps.ingestion.embeddings import get_embedding
    from apps.ledger.models import Chunk

    try:
        query_embedding = get_embedding(query, prefix=settings.EMBED_QUERY_PREFIX)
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


def search_chunks_lexical(
    company_id: str,
    query: str,
    k: int = 5,
) -> list["Chunk"]:
    """Keyword search with Postgres full-text ranking.

    Exact figures are what dense retrieval loses: an embedding blurs
    "416,161" into something near every other large number, while a term match
    does not. ts_rank_cd ranks by how many query terms a passage covers and how
    close together they sit.
    """
    from django.contrib.postgres.search import SearchQuery, SearchRank

    from apps.ledger.lexical import CONFIG, lexical_query_terms, lexical_vector
    from apps.ledger.models import Chunk

    terms = lexical_query_terms(query)
    if not terms:
        return []

    search_query = SearchQuery(terms, config=CONFIG, search_type="raw")
    return list(
        Chunk.objects
        .filter(filing__company_id=company_id)
        .annotate(lexical_rank=SearchRank(lexical_vector(), search_query, cover_density=True))
        .filter(lexical_rank__gt=0)
        .select_related("filing")
        .order_by("-lexical_rank")[:k]
    )


def reciprocal_rank_fusion(rankings: list[list["Chunk"]], k: int = 60) -> list["Chunk"]:
    """Merge ranked lists by rank position, not score.

    Cosine similarity and ts_rank_cd are on different scales and neither is
    calibrated, so only the ordering is comparable. RRF sums 1/(k + rank) over
    the lists a chunk appears in; k=60 is the value the original paper used and
    what the Postgres hybrid-search write-ups assume.
    """
    scores: dict[str, float] = {}
    seen: dict[str, "Chunk"] = {}
    for ranking in rankings:
        for rank, chunk in enumerate(ranking):
            key = str(chunk.id)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
            seen.setdefault(key, chunk)
    ordered = sorted(scores, key=lambda key: -scores[key])
    for key in ordered:
        seen[key].rrf_score = scores[key]
    return [seen[key] for key in ordered]


def retrieve(
    company_id: str,
    query: str,
    k: int = 5,
    strategy: str | None = None,
    pool: int | None = None,
) -> list["Chunk"]:
    """Top-k chunks for a query under the configured strategy.

    Args:
        strategy: ``dense``, ``lexical`` or ``hybrid_rrf``; defaults to
            ``settings.RETRIEVAL_STRATEGY``
        pool: how deep each strategy ranks before fusion (hybrid only).
            Fusing deep pools and cutting afterwards is what makes hybrid beat
            either half; fusing only the top 5 does not.
    """
    from django.conf import settings

    strategy = strategy or getattr(settings, "RETRIEVAL_STRATEGY", "dense")
    if strategy == "dense":
        return search_chunks_real(company_id, query, k)
    if strategy == "lexical":
        return search_chunks_lexical(company_id, query, k)
    if strategy == "hybrid_rrf":
        depth = pool or getattr(settings, "RETRIEVAL_POOL", 30)
        fused = reciprocal_rank_fusion([
            search_chunks_real(company_id, query, depth),
            search_chunks_lexical(company_id, query, depth),
        ])
        return fused[:k]
    raise ValueError(f"unknown retrieval strategy {strategy!r}")
