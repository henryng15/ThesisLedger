"""Claim classification against SEC filing evidence.

Uses LangChain RAG to retrieve relevant chunks and classify claims as
supported, contradicted, or insufficient_evidence.

LangChain components used:
- ChatOllama: LLM wrapper for Ollama
- ChatPromptTemplate: Structured prompts
- StrOutputParser: Output parsing
- RunnablePassthrough: Chain composition
- Custom retriever wrapping pgvector search
"""

import logging
from typing import Literal, Optional

from django.conf import settings

from apps.core.ollama import ollama_headers
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field

from apps.core.llm import complete_json
from apps.ingestion.search import RetrievalUnavailable, retrieve

logger = logging.getLogger(__name__)


class ChunkRetriever:
    """LangChain-compatible retriever wrapping pgvector search.

    Converts database Chunk objects to LangChain Documents for use
    in retrieval chains.
    """

    def __init__(self, company_id: str, k: int = 5):
        self.company_id = company_id
        self.k = k

    def get_relevant_documents(self, query: str) -> list[Document]:
        """Retrieve relevant chunks as LangChain Documents."""
        chunks = retrieve(self.company_id, query, k=self.k)

        documents = []
        for chunk in chunks:
            metadata = {
                "chunk_id": str(chunk.id),
                "section": chunk.section,
                "filing_type": chunk.filing.filing_type,
                "period_end": str(chunk.filing.period_end),
                "source_url": chunk.filing.source_url,
            }
            doc = Document(page_content=chunk.text, metadata=metadata)
            documents.append(doc)

        return documents

    def invoke(self, query: str) -> list[Document]:
        """Invoke retriever (for LCEL compatibility)."""
        return self.get_relevant_documents(query)


class ClassificationResult(BaseModel):
    """Structured output for claim classification."""

    status: Literal["supported", "contradicted", "insufficient_evidence"] = Field(
        description="Whether the claim is supported, contradicted, or has insufficient evidence"
    )
    explanation: str = Field(
        description="1-2 sentence explanation of the classification"
    )
    quote: str = Field(
        description="Exact quote from the filing that supports the classification (empty if insufficient_evidence)"
    )
    chunk_id: Optional[str] = Field(
        default=None,
        description="ID of the chunk containing the quote"
    )
    similarity: Optional[float] = Field(
        default=None,
        description="Cosine similarity between the claim and the cited chunk"
    )
    error: Optional[str] = Field(
        default=None,
        description="Set when no verdict was reached (retrieval or LLM failure); the "
        "insufficient_evidence status is then a placeholder, not a judgement"
    )
    backend: Optional[str] = Field(
        default=None,
        description="What produced the verdict: ollama, a fallback LLM, or nli"
    )
    confidence: Optional[float] = Field(
        default=None,
        description="Verifier probability behind the verdict (nli backend only)"
    )
    scores: Optional[dict] = Field(
        default=None,
        description="Best P(entailment) and P(contradiction) over the passages (nli backend), "
        "kept so decision thresholds can be tuned offline"
    )
    passages: Optional[list] = Field(
        default=None,
        description="Per retrieved passage, in retrieval order: chunk id, filing form and "
        "period, and the verifier's three probabilities (nli backend). For offline analysis."
    )


CLASSIFICATION_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are a financial analyst verifying investment claims against SEC filings.

Given a claim and evidence from SEC filings, determine if the claim is:
- "supported": The evidence clearly supports the claim
- "contradicted": The evidence contradicts or disproves the claim
- "insufficient_evidence": The evidence doesn't directly address the claim

IMPORTANT:
- Only use "supported" if there's clear evidence FOR the claim
- Only use "contradicted" if there's clear evidence AGAINST the claim
- Use "insufficient_evidence" if the passages don't directly address the claim
- The quote MUST be an exact substring from the provided evidence
- If insufficient_evidence, leave quote empty

Reply with JSON only, exactly these three keys:
{{"status": "supported|contradicted|insufficient_evidence", "explanation": "1-2 sentences", "quote": "exact substring, or empty"}}"""),
    ("human", """Claim to verify:
{claim}

Evidence from {company} SEC filings:
---
{evidence}
---

Classify this claim based on the evidence provided."""),
])


def get_llm(model: Optional[str] = None) -> ChatOllama:
    """Get configured LLM instance."""
    return ChatOllama(
        model=model or settings.OLLAMA_MODEL,
        base_url=settings.OLLAMA_URL,
        # Ollama sits behind a token-authenticated gateway when it runs off-host.
        client_kwargs={"headers": ollama_headers()},
        temperature=0.0,
        format="json",
    )


VALID_STATUSES = {"supported", "contradicted", "insufficient_evidence"}


def _normalize(text: str) -> str:
    """Collapse whitespace so a quote still matches its source.

    Filing tables come out of the HTML with newlines between every cell, so a
    model that quotes "Services 75.4% 73.9%" is quoting real text that exact
    substring matching would reject. Collapsing runs of whitespace on both
    sides keeps the guarantee — the words must still appear, in order, in a
    retrieved chunk — while dropping a difference that carries no meaning.
    """
    return " ".join(text.split())

# Shape requested from the fallback provider, which enforces it natively.
CLASSIFICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": sorted(VALID_STATUSES)},
        "explanation": {"type": "string"},
        "quote": {"type": "string"},
    },
    "required": ["status", "explanation", "quote"],
    "additionalProperties": False,
}


def _parse_classification(content: str) -> ClassificationResult:
    """Turn the model's JSON reply into a ClassificationResult.

    A 3B model does not always honour the requested key names, so accept a few
    aliases and fall back to insufficient_evidence rather than raising — an
    unparseable answer is exactly the case where we should not assert a verdict.
    """
    import json

    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        logger.warning("Classifier returned non-JSON: %s", str(content)[:120])
        return ClassificationResult(
            status="insufficient_evidence",
            explanation="Model did not return parseable JSON.",
            quote="",
            chunk_id=None,
        )

    if not isinstance(data, dict):
        data = {}

    status = data.get("status") or data.get("classification") or data.get("verdict")
    status = str(status).strip().lower().replace(" ", "_") if status else ""
    if status not in VALID_STATUSES:
        logger.warning("Classifier returned unknown status %r", status)
        status = "insufficient_evidence"

    return ClassificationResult(
        status=status,
        explanation=str(data.get("explanation") or data.get("reason") or "")[:1000],
        quote=str(data.get("quote") or data.get("evidence") or ""),
        chunk_id=None,
    )


def classify_claim(
    claim_text: str,
    company_id: str,
    company_ticker: str,
    k: int | None = None,
) -> ClassificationResult:
    """Classify a claim against SEC filing evidence.

    Args:
        claim_text: The claim to verify
        company_id: UUID of the company
        company_ticker: Ticker for display
        k: Number of chunks to retrieve; defaults to settings.RETRIEVAL_K

    Returns:
        ClassificationResult with status, explanation, and quote
    """
    k = k if k is not None else settings.RETRIEVAL_K

    # Retrieve relevant chunks
    try:
        chunks = retrieve(company_id, claim_text, k=k)
    except RetrievalUnavailable as e:
        logger.error(f"Retrieval unavailable for claim {claim_text[:50]}...: {e}")
        return ClassificationResult(
            status="insufficient_evidence",
            explanation=f"Retrieval unavailable, so the claim was not checked: {e}",
            quote="",
            chunk_id=None,
            error=f"retrieval: {e}",
        )

    if not chunks:
        logger.warning(f"No chunks found for claim classification: {claim_text[:50]}...")
        return ClassificationResult(
            status="insufficient_evidence",
            explanation="No relevant passages found in the company's SEC filings.",
            quote="",
            chunk_id=None,
        )

    if settings.VERIFIER_BACKEND == "nli":
        return _classify_with_nli(claim_text, chunks)

    # Format evidence for prompt
    evidence_parts = []
    chunk_map = {}
    for i, chunk in enumerate(chunks):
        chunk_map[str(i)] = chunk
        section_info = f"[{chunk.section}]" if chunk.section else ""
        evidence_parts.append(f"Passage {i+1} {section_info}:\n{chunk.text}")

    evidence_text = "\n\n".join(evidence_parts)

    try:
        # Deliberately not .with_structured_output(): on Ollama, schema-constrained
        # decoding measured 522s vs 78s for the same 5-passage prompt, and gave a
        # worse verdict. The prompt asks for the shape; we validate it ourselves.
        rendered = CLASSIFICATION_PROMPT.invoke({
            "claim": claim_text,
            "company": company_ticker,
            "evidence": evidence_text,
        })
        raw, backend = complete_json(rendered, schema=CLASSIFICATION_SCHEMA)
        if backend != "ollama":
            logger.info("Classified via %s fallback", backend)
        result = _parse_classification(raw)
        result.backend = backend

        # A verdict that is not insufficient_evidence must carry a quote found
        # verbatim in a retrieved chunk. Two ways that fails — the model
        # returns no quote at all, or returns one that is not in the source —
        # and both must downgrade. Asserting support we cannot cite is exactly
        # the failure this product exists to avoid.
        if result.status != "insufficient_evidence":
            matched_chunk = None
            if result.quote:
                needle = _normalize(result.quote)
                matched_chunk = next(
                    (c for c in chunks if needle in _normalize(c.text)), None
                )

            if matched_chunk is None:
                reason = "no quote returned" if not result.quote else "quote not found in sources"
                logger.warning(
                    "Downgrading %s to insufficient_evidence: %s", result.status, reason
                )
                result.explanation = (
                    f"Could not verify a citation ({reason}). "
                    f"Original assessment: {result.explanation}"
                )
                result.status = "insufficient_evidence"
                result.quote = ""
                result.chunk_id = None
            else:
                result.chunk_id = str(matched_chunk.id)
                distance = getattr(matched_chunk, "distance", None)
                if distance is not None:
                    result.similarity = 1.0 - float(distance)

        logger.info(f"Classified claim as {result.status}: {claim_text[:50]}...")
        return result

    except Exception as e:
        logger.error(f"Classification failed: {e}")
        return ClassificationResult(
            status="insufficient_evidence",
            explanation=f"Classification failed due to error: {str(e)}",
            quote="",
            chunk_id=None,
            error=f"llm: {e}",
        )


def _classify_with_nli(claim_text: str, chunks: list) -> ClassificationResult:
    """Verdict from the fine-tuned cross-encoder (apps/rag/verifier.py)."""
    from apps.rag import verifier

    try:
        probs = verifier.score_passages(claim_text, chunks)
        v = verifier.decide(claim_text, chunks, probs=probs)
    except Exception as e:
        logger.error(f"NLI verification failed: {e}")
        return ClassificationResult(
            status="insufficient_evidence",
            explanation=f"Verification failed due to error: {e}",
            quote="",
            error=f"nli: {e}",
        )

    scores = {"p_entail": v.p_entail, "p_contradict": v.p_contradict}
    passages = [_passage_record(chunk, row) for chunk, row in zip(chunks, probs)]
    if v.chunk is None:
        return ClassificationResult(
            status="insufficient_evidence",
            explanation=(
                "None of the retrieved passages clearly supports or refutes the claim "
                f"(best support {v.p_entail:.2f}, best contradiction {v.p_contradict:.2f})."
            ),
            quote="",
            backend="nli",
            confidence=v.confidence,
            scores=scores,
            passages=passages,
        )

    distance = getattr(v.chunk, "distance", None)
    section = f" in {v.chunk.section}" if getattr(v.chunk, "section", "") else ""
    verb = "supports" if v.status == "supported" else "contradicts"
    return ClassificationResult(
        status=v.status,
        explanation=f"A passage{section} {verb} the claim (verifier confidence {v.confidence:.2f}).",
        quote=v.quote,
        chunk_id=str(v.chunk.id),
        similarity=1.0 - float(distance) if distance is not None else None,
        backend="nli",
        confidence=v.confidence,
        scores=scores,
        passages=passages,
    )


def _passage_record(chunk, probs) -> dict:
    filing = getattr(chunk, "filing", None)
    period = getattr(filing, "period_end", None)
    return {
        "chunk_id": str(chunk.id),
        "form": getattr(filing, "filing_type", None),
        "period_end": period.isoformat() if period else None,
        "p_entail": round(float(probs[0]), 4),
        "p_neutral": round(float(probs[1]), 4),
        "p_contradict": round(float(probs[2]), 4),
    }


def classify_claim_simple(
    claim_text: str,
    evidence_text: str,
    company_ticker: str,
) -> ClassificationResult:
    """Classify with pre-fetched evidence (for testing/pipeline use)."""
    try:
        # Deliberately not .with_structured_output(): on Ollama, schema-constrained
        # decoding measured 522s vs 78s for the same 5-passage prompt, and gave a
        # worse verdict. The prompt asks for the shape; we validate it ourselves.
        rendered = CLASSIFICATION_PROMPT.invoke({
            "claim": claim_text,
            "company": company_ticker,
            "evidence": evidence_text,
        })
        raw, backend = complete_json(rendered, schema=CLASSIFICATION_SCHEMA)
        if backend != "ollama":
            logger.info("Classified via %s fallback", backend)
        result = _parse_classification(raw)
        return result

    except Exception as e:
        logger.error(f"Simple classification failed: {e}")
        return ClassificationResult(
            status="insufficient_evidence",
            explanation=str(e),
            quote="",
            chunk_id=None,
        )


def build_rag_chain(company_id: str, company_ticker: str, k: int = 5):
    """Build a LangChain RAG chain for claim classification.

    Uses LCEL (LangChain Expression Language) to compose:
    1. Retriever: ChunkRetriever wrapping pgvector
    2. Prompt: Classification prompt template
    3. LLM: ChatOllama with structured output

    Args:
        company_id: UUID of company to search
        company_ticker: Ticker for display in prompt
        k: Number of chunks to retrieve

    Returns:
        Runnable chain that takes claim text and returns ClassificationResult
    """
    retriever = ChunkRetriever(company_id, k=k)
    llm = get_llm()

    def format_docs(docs: list[Document]) -> str:
        """Format retrieved documents for the prompt."""
        parts = []
        for i, doc in enumerate(docs):
            section = doc.metadata.get("section", "")
            section_info = f"[{section}]" if section else ""
            parts.append(f"Passage {i+1} {section_info}:\n{doc.page_content}")
        return "\n\n".join(parts)

    # Build the chain using LCEL
    chain = (
        {
            "claim": RunnablePassthrough(),
            "company": lambda _: company_ticker,
            "evidence": lambda x: format_docs(retriever.invoke(x)),
        }
        | CLASSIFICATION_PROMPT
        | llm
    )

    return chain


def classify_with_chain(
    claim_text: str,
    company_id: str,
    company_ticker: str,
    k: int = 5,
) -> ClassificationResult:
    """Classify using LangChain RAG chain.

    Alternative to classify_claim() that uses pure LangChain composition.
    Demonstrates LCEL pattern for RAG.

    Args:
        claim_text: Claim to verify
        company_id: UUID of company
        company_ticker: Ticker for display
        k: Number of chunks to retrieve

    Returns:
        ClassificationResult with status, explanation, quote
    """
    try:
        chain = build_rag_chain(company_id, company_ticker, k)
        result = chain.invoke(claim_text)

        # Note: This version doesn't do quote verification
        # Use classify_claim() for production with verification
        logger.info(f"Chain classified claim as {result.status}")
        return result

    except Exception as e:
        logger.error(f"Chain classification failed: {e}")
        return ClassificationResult(
            status="insufficient_evidence",
            explanation=f"Classification error: {str(e)}",
            quote="",
            chunk_id=None,
        )
