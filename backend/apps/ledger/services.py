"""Business logic for analysis jobs and evidence creation.

This module separates domain logic from views, making it testable and
reusable from both synchronous views and async Celery tasks.
"""

import hashlib
import json
import logging
import random
from typing import TYPE_CHECKING

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.ledger.models import AnalysisJob, Claim, Evidence, Thesis

if TYPE_CHECKING:
    from collections.abc import Sequence


logger = logging.getLogger(__name__)


def compute_cache_key(thesis: Thesis) -> str:
    """SHA-256 over everything that determines an analysis result.

    The approved claims are what actually get verified, so editing, adding or
    un-approving one must miss the cache. PIPELINE_VERSION does the same when
    the model, prompt or retrieval changes, so stale verdicts are not served.
    """
    approved = sorted(
        (str(claim.id), claim.text) for claim in thesis.claims.filter(is_approved=True)
    )
    payload = json.dumps(
        {
            "ticker": thesis.company.ticker,
            "claims": approved,
            "pipeline": settings.PIPELINE_VERSION,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def create_analysis_job(thesis: Thesis) -> AnalysisJob:
    """Create a new pending AnalysisJob for the given thesis."""
    approved_claims = thesis.claims.filter(is_approved=True)
    cache_key = compute_cache_key(thesis)

    job = AnalysisJob.objects.create(
        thesis=thesis,
        status=AnalysisJob.Status.PENDING,
        total_claims=approved_claims.count(),
        cache_key=cache_key,
    )
    return job


def start_job(job: AnalysisJob) -> None:
    """Mark job as running, clearing anything left by a previous attempt.

    A Celery retry re-enters here after fail_job, so the error, progress and
    finish time from the failed attempt must not survive into the new one.
    """
    job.status = AnalysisJob.Status.RUNNING
    job.started_at = timezone.now()
    job.finished_at = None
    job.error = ""
    job.progress = 0
    job.save(
        update_fields=["status", "started_at", "finished_at", "error", "progress", "updated_at"]
    )


def complete_job(job: AnalysisJob) -> None:
    """Mark job as done with finish timestamp."""
    job.status = AnalysisJob.Status.DONE
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "finished_at", "updated_at"])


def fail_job(job: AnalysisJob, error: str) -> None:
    """Mark job as failed with error message."""
    job.status = AnalysisJob.Status.FAILED
    job.error = error
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "error", "finished_at", "updated_at"])


def update_job_progress(job: AnalysisJob, progress: int) -> None:
    """Update progress counter (claims processed so far)."""
    job.progress = progress
    job.save(update_fields=["progress", "updated_at"])


def write_mock_evidence(job: AnalysisJob, claims: "Sequence[Claim]") -> None:
    """Write mock Evidence rows for testing before real AI is wired.

    Creates one Evidence per claim with random status. Used during Day 1
    development before LangGraph pipeline is ready.
    """
    statuses = [
        Evidence.Status.SUPPORTED,
        Evidence.Status.CONTRADICTED,
        Evidence.Status.INSUFFICIENT,
    ]
    explanations = {
        Evidence.Status.SUPPORTED: "The filing supports this claim based on reported figures.",
        Evidence.Status.CONTRADICTED: "The filing data contradicts this claim.",
        Evidence.Status.INSUFFICIENT: "No relevant passage found in retrieved chunks.",
    }
    quotes = {
        Evidence.Status.SUPPORTED: "Revenue increased 15% year over year.",
        Evidence.Status.CONTRADICTED: "Margins declined compared to prior period.",
        Evidence.Status.INSUFFICIENT: "",
    }

    for i, claim in enumerate(claims):
        status = random.choice(statuses)
        Evidence.objects.create(
            job=job,
            claim=claim,
            status=status,
            explanation=explanations[status],
            quote=quotes[status],
            chunk=None,
            similarity=round(random.uniform(0.6, 0.9), 2) if status != Evidence.Status.INSUFFICIENT else None,
        )
        update_job_progress(job, i + 1)


def run_mock_analysis(job: AnalysisJob) -> None:
    """Execute mock analysis flow for Day 1 testing.

    This will be replaced by run_real_analysis() once LangGraph is wired.
    """
    try:
        start_job(job)
        claims = list(job.thesis.claims.filter(is_approved=True))
        write_mock_evidence(job, claims)
        complete_job(job)
    except Exception as e:
        fail_job(job, str(e))
        raise


def run_real_analysis(job: AnalysisJob) -> None:
    """Verify the thesis's approved claims with the LangGraph pipeline.

    The approved claims are passed in and every result is matched back to its
    claim by id. Evidence is replaced atomically, so a retried job neither
    duplicates rows nor leaves a partial set behind.
    """
    from apps.ledger.models import Chunk
    from apps.rag.graph import run_analysis

    try:
        start_job(job)

        thesis = job.thesis
        company = thesis.company
        claims = list(thesis.claims.filter(is_approved=True).order_by("ordinal"))

        results = run_analysis(
            thesis_id=str(thesis.id),
            claims=[{"id": str(claim.id), "text": claim.text} for claim in claims],
            company_id=str(company.id),
            company_ticker=company.ticker,
        )

        # An infrastructure failure is not an evidence verdict. Do not persist
        # placeholders or mark a partially checked analysis as successful.
        for result in results:
            if result.get("error"):
                raise RuntimeError(f"Claim verification failed: {result['error']}")

        claims_by_id = {str(claim.id): claim for claim in claims}
        chunk_ids = [r["chunk_id"] for r in results if r.get("chunk_id")]
        chunks_by_id = {str(c.id): c for c in Chunk.objects.filter(id__in=chunk_ids)}

        with transaction.atomic():
            job.evidence.all().delete()
            written = 0
            for result in results:
                claim = claims_by_id.get(result["claim_id"])
                if claim is None:
                    logger.warning("Dropping result for unknown claim %s", result["claim_id"])
                    continue
                Evidence.objects.create(
                    job=job,
                    claim=claim,
                    status=result["status"],
                    explanation=result["explanation"],
                    quote=result.get("quote", ""),
                    chunk=chunks_by_id.get(result.get("chunk_id") or ""),
                    similarity=result.get("similarity"),
                )
                written += 1

        update_job_progress(job, written)
        complete_job(job)

    except Exception as e:
        fail_job(job, str(e))
        raise


def write_claims(thesis: Thesis) -> list[Claim]:
    """Generate claims for a thesis and replace any existing ones.

    Shared by the Celery task and the inline path, so both leave the thesis in
    the same state.

    On failure the thesis is marked CLAIMS_FAILED with the reason and the error
    is re-raised; existing claims are left untouched. Nothing is substituted,
    because a claim the user did not ask for, filed under a status that says
    extraction succeeded, is worse than a visible failure they can retry.
    """
    from apps.ledger.claim_generation import ClaimExtractionError, generate_claims

    try:
        texts = generate_claims(thesis)[: Claim.MAX_PER_THESIS]
    except ClaimExtractionError as e:
        logger.warning("Claim extraction failed for thesis %s: %s", thesis.id, e)
        thesis.status = Thesis.Status.CLAIMS_FAILED
        thesis.claims_error = str(e)[:1000]
        thesis.save(update_fields=["status", "claims_error", "updated_at"])
        raise

    with transaction.atomic():
        thesis.claims.all().delete()
        claims = Claim.objects.bulk_create(
            [
                Claim(thesis=thesis, ordinal=ordinal, text=text, origin=Claim.Origin.LLM)
                for ordinal, text in enumerate(texts)
            ]
        )
        thesis.status = Thesis.Status.CLAIMS_GENERATED
        thesis.claims_error = ""
        thesis.save(update_fields=["status", "claims_error", "updated_at"])

    return claims
