"""Claim extraction seam over the LangChain pipeline.

There is deliberately no fallback here. Writing substitute claims when the
model fails tells the user their thesis was processed when it was not.
"""

from apps.ledger.models import Claim, Thesis
from apps.rag.extraction import ClaimExtractionError, generate_claims_llm

MAX_CLAIMS = Claim.MAX_PER_THESIS

__all__ = ["ClaimExtractionError", "MAX_CLAIMS", "generate_claims"]


def generate_claims(thesis: Thesis) -> list[str]:
    """Return at most MAX_CLAIMS testable statements extracted from the thesis.

    Raises:
        ClaimExtractionError: propagated from the extractor, so the caller can
            mark the thesis failed rather than persist anything.
    """
    ticker = thesis.company.ticker if thesis.company_id else ""
    return generate_claims_llm(thesis.text, ticker)[:MAX_CLAIMS]
