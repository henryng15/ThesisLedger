"""LangGraph pipeline for thesis analysis.

Classifies each of the thesis's *approved* claims against SEC filing evidence.

The claims come in as input. Extraction is a separate, earlier step
(`claims:generate`) whose output the user reviews, edits and approves; re-running
it here would verify a different, freshly generated set of claims and attach
the verdicts to the approved ones by position.
"""

import logging
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, StateGraph

from apps.rag.classification import classify_claim

logger = logging.getLogger(__name__)


class ClaimInput(TypedDict):
    """An approved claim to verify."""

    id: str
    text: str


class ClaimResult(TypedDict):
    """Result for a single claim."""

    claim_id: str
    claim_text: str
    claim_ordinal: int
    status: str
    explanation: str
    quote: str
    chunk_id: str | None
    similarity: float | None
    error: str | None


class AnalysisState(TypedDict):
    """State passed through the analysis graph."""

    thesis_id: str
    company_id: str
    company_ticker: str
    claims: list[ClaimInput]
    current_claim_idx: int
    results: Annotated[list[ClaimResult], operator.add]
    error: str | None


def classify_claim_node(state: AnalysisState) -> dict:
    """Classify the current claim against evidence."""
    idx = state["current_claim_idx"]
    claims = state["claims"]

    if idx >= len(claims):
        return {}

    claim = claims[idx]
    logger.info(f"Classifying claim {idx + 1}/{len(claims)}: {claim['text'][:50]}...")

    try:
        result = classify_claim(
            claim_text=claim["text"],
            company_id=state["company_id"],
            company_ticker=state["company_ticker"],
        )
        claim_result: ClaimResult = {
            "claim_id": claim["id"],
            "claim_text": claim["text"],
            "claim_ordinal": idx,
            "status": result.status,
            "explanation": result.explanation,
            "quote": result.quote,
            "chunk_id": result.chunk_id,
            "similarity": result.similarity,
            "error": result.error,
        }
    except Exception as e:
        logger.error(f"Classification failed for claim {idx}: {e}")
        claim_result = {
            "claim_id": claim["id"],
            "claim_text": claim["text"],
            "claim_ordinal": idx,
            "status": "insufficient_evidence",
            "explanation": f"Classification error: {str(e)}",
            "quote": "",
            "chunk_id": None,
            "similarity": None,
            "error": f"{type(e).__name__}: {e}",
        }

    return {"results": [claim_result], "current_claim_idx": idx + 1}


def should_continue(state: AnalysisState) -> str:
    """Determine if we should continue classifying or end."""
    if state.get("error"):
        return END
    if state["current_claim_idx"] < len(state["claims"]):
        return "classify"
    return END


def build_analysis_graph() -> StateGraph:
    """Build the LangGraph for thesis analysis."""
    graph = StateGraph(AnalysisState)
    graph.add_node("classify", classify_claim_node)
    graph.set_entry_point("classify")
    graph.add_conditional_edges("classify", should_continue)
    return graph.compile()


# Compiled graph instance
analysis_pipeline = build_analysis_graph()


def run_analysis(
    thesis_id: str,
    claims: list[ClaimInput],
    company_id: str,
    company_ticker: str,
) -> list[ClaimResult]:
    """Run the analysis pipeline over the given approved claims.

    Args:
        thesis_id: UUID of the thesis (for logging)
        claims: Approved claims as ``{"id", "text"}`` dicts, in display order
        company_id: UUID of the company whose filings are searched
        company_ticker: Ticker for display

    Returns:
        One ClaimResult per input claim, each carrying the input's ``claim_id``
    """
    initial_state: AnalysisState = {
        "thesis_id": thesis_id,
        "company_id": company_id,
        "company_ticker": company_ticker,
        "claims": list(claims),
        "current_claim_idx": 0,
        "results": [],
        "error": None,
    }

    logger.info(f"Starting analysis pipeline for thesis {thesis_id} ({len(claims)} claims)")

    try:
        final_state = analysis_pipeline.invoke(initial_state)

        if final_state.get("error"):
            logger.error(f"Pipeline error: {final_state['error']}")
            raise RuntimeError(final_state["error"])

        logger.info(f"Analysis complete: {len(final_state['results'])} claims processed")
        return final_state["results"]

    except Exception as e:
        logger.exception(f"Analysis pipeline failed: {e}")
        raise
