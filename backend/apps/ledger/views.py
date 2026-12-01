"""REST API views for ThesisLedger.

Shapes come from docs/api_contract.md. Thesis and claim endpoints hit the
database. Analysis job endpoints now use real AnalysisJob model.
"""

import logging

from django.db import transaction
from django.db.models import Count
from kombu.exceptions import OperationalError as KombuOperationalError
from rest_framework import status as http
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.ledger.models import AnalysisJob, Claim, Company, Thesis
from apps.ledger.uploads.handlers import save_uploaded_file
from apps.ledger.serializers import (
    ClaimApproveSerializer,
    ClaimSerializer,
    ClaimUpdateSerializer,
    CompanySerializer,
    ThesisCreateSerializer,
    ThesisSerializer,
)
from apps.ledger.cache import get_cached_job_id, set_cached_job_id
from apps.ledger.services import compute_cache_key, create_analysis_job, write_claims
from apps.rag.extraction import ClaimExtractionError

logger = logging.getLogger(__name__)


def api_error(code: str, message: str, status_code: int, field: str | None = None) -> Response:
    """Standard error envelope from the API contract."""
    return Response(
        {"error": {"code": code, "message": message, "field": field}}, status=status_code
    )


def _first_error(serializer) -> tuple[str, str]:
    field, messages = next(iter(serializer.errors.items()))
    return field, str(messages[0])


def _thesis_queryset():
    return Thesis.objects.select_related("company").prefetch_related("claims")


@api_view(["POST"])
def upload_file(request: Request) -> Response:
    uploaded_file = request.FILES.get("file")
    if uploaded_file is None:
        return api_error("validation_error", "A file is required.", http.HTTP_400_BAD_REQUEST, "file")

    metadata = save_uploaded_file(uploaded_file)
    return Response(metadata, status=http.HTTP_201_CREATED)


@api_view(["GET"])
def company_list(request: Request) -> Response:
    """List active companies with filing counts."""
    companies = (
        Company.objects.filter(is_active=True)
        .annotate(filing_count=Count("filings"))
        .order_by("ticker")
    )
    return Response({"results": CompanySerializer(companies, many=True).data})


@api_view(["POST"])
def thesis_create(request: Request) -> Response:
    """Create a new thesis for a company."""
    serializer = ThesisCreateSerializer(data=request.data)
    if not serializer.is_valid():
        field, message = _first_error(serializer)
        return api_error("validation_error", message, http.HTTP_400_BAD_REQUEST, field)

    company = Company.objects.filter(
        id=serializer.validated_data["company_id"], is_active=True
    ).first()
    if company is None:
        return api_error(
            "not_found", "No active company with that id.", http.HTTP_404_NOT_FOUND, "company_id"
        )

    thesis = Thesis.objects.create(company=company, text=serializer.validated_data["text"])
    return Response(ThesisSerializer(thesis).data, status=http.HTTP_201_CREATED)


@api_view(["GET"])
def thesis_detail(request: Request, thesis_id: str) -> Response:
    """Get thesis with its claims."""
    thesis = _thesis_queryset().filter(id=thesis_id).first()
    if thesis is None:
        return api_error("not_found", "No thesis with that id.", http.HTTP_404_NOT_FOUND)

    return Response(ThesisSerializer(thesis).data)


@api_view(["POST"])
def claims_generate(request: Request, thesis_id: str) -> Response:
    """Generate claims for a thesis using LLM."""
    thesis = _thesis_queryset().filter(id=thesis_id).first()
    if thesis is None:
        return api_error("not_found", "No thesis with that id.", http.HTTP_404_NOT_FOUND)

    force = bool(request.data.get("force", False)) if isinstance(request.data, dict) else False
    if thesis.claims.exists() and not force:
        return api_error(
            "conflict",
            "Claims already exist for this thesis. Send {\"force\": true} to regenerate.",
            http.HTTP_409_CONFLICT,
        )

    # Each attempt starts clean. With a real worker the task has not run when
    # this request checks the status below, so a failure left by the previous
    # attempt would read back as this one's and answer 503 for work that is in
    # progress - and, on a retry, about to succeed.
    thesis.status = Thesis.Status.DRAFT
    thesis.claims_error = ""
    thesis.save(update_fields=["status", "claims_error", "updated_at"])

    # Extraction is an API call that can take tens of seconds. Hand it to a
    # worker and let the client poll the thesis, the same shape as analyze.
    try:
        from apps.ledger.tasks import generate_claims_task

        generate_claims_task.apply_async(args=[str(thesis.id)], retry=False)
    except (ImportError, KombuOperationalError, OSError) as exc:
        logger.warning("Celery enqueue failed (%s); generating claims inline", exc)
        try:
            write_claims(thesis)
        except ClaimExtractionError:
            pass  # write_claims recorded the reason on the thesis

    # The work may already be done: inline above, or a worker running eagerly.
    # Report what is true now rather than the status this request started with.
    thesis.refresh_from_db()
    if thesis.status == Thesis.Status.CLAIMS_FAILED:
        return api_error(
            "llm_unavailable",
            f"Claim extraction failed and no claims were saved: {thesis.claims_error} "
            f"Retry this request.",
            http.HTTP_503_SERVICE_UNAVAILABLE,
        )

    # Claims only once this attempt has produced them: during a forced
    # regenerate the previous claims are still in the table until the worker
    # replaces them, and returning those would pass them off as the result.
    done = thesis.status == Thesis.Status.CLAIMS_GENERATED
    claims = thesis.claims.order_by("ordinal") if done else Claim.objects.none()
    return Response(
        {
            "thesis_id": str(thesis.id),
            "status": thesis.status,
            "claims_error": thesis.claims_error,
            "claims": ClaimSerializer(claims, many=True).data,
        },
        status=http.HTTP_202_ACCEPTED,
    )


@api_view(["PATCH", "DELETE"])
def claim_detail(request: Request, claim_id: str) -> Response:
    """Update or delete a claim."""
    claim = Claim.objects.filter(id=claim_id).first()
    if claim is None:
        return api_error("not_found", "No claim with that id.", http.HTTP_404_NOT_FOUND)

    if request.method == "DELETE":
        claim.delete()
        return Response(status=http.HTTP_204_NO_CONTENT)

    serializer = ClaimUpdateSerializer(data=request.data)
    if not serializer.is_valid():
        field, message = _first_error(serializer)
        return api_error("validation_error", message, http.HTTP_400_BAD_REQUEST, field)

    claim.text = serializer.validated_data["text"]
    claim.origin = Claim.Origin.USER
    claim.save(update_fields=["text", "origin", "updated_at"])
    return Response(ClaimSerializer(claim).data)


@api_view(["POST"])
def claims_approve(request: Request, thesis_id: str) -> Response:
    """Approve selected claims for analysis."""
    thesis = _thesis_queryset().filter(id=thesis_id).first()
    if thesis is None:
        return api_error("not_found", "No thesis with that id.", http.HTTP_404_NOT_FOUND)

    serializer = ClaimApproveSerializer(data=request.data)
    if not serializer.is_valid():
        field, message = _first_error(serializer)
        return api_error("validation_error", message, http.HTTP_400_BAD_REQUEST, field)

    requested = [str(claim_id) for claim_id in serializer.validated_data["claim_ids"]]
    owned = {str(pk) for pk in thesis.claims.values_list("id", flat=True)}
    unknown = [claim_id for claim_id in requested if claim_id not in owned]
    if unknown:
        return api_error(
            "validation_error",
            f"Claim ids not on this thesis: {', '.join(unknown)}.",
            http.HTTP_400_BAD_REQUEST,
            "claim_ids",
        )

    with transaction.atomic():
        thesis.claims.exclude(id__in=requested).update(is_approved=False)
        thesis.claims.filter(id__in=requested).update(is_approved=True)
        thesis.status = Thesis.Status.APPROVED
        thesis.save(update_fields=["status", "updated_at"])

    return Response(
        {"thesis_id": str(thesis.id), "status": thesis.status, "approved_claim_ids": requested}
    )


@api_view(["POST"])
def thesis_analyze(request: Request, thesis_id: str) -> Response:
    """Start an analysis job for a thesis.

    Creates an AnalysisJob, checks the cache for a duplicate request, and
    enqueues the Celery task (or runs synchronously when Celery is absent).
    """
    thesis = Thesis.objects.select_related("company").filter(id=thesis_id).first()
    if thesis is None:
        return api_error("not_found", "No thesis with that id.", http.HTTP_404_NOT_FOUND)

    approved = thesis.claims.filter(is_approved=True).count()
    if approved == 0:
        return api_error(
            "validation_error",
            "Approve at least one claim before running an analysis.",
            http.HTTP_400_BAD_REQUEST,
            "claim_ids",
        )

    # Cache-aside: Redis first, then the job table. Redis is an optimisation,
    # so a cache miss or an unreachable Redis both just fall through.
    cache_key = compute_cache_key(thesis)
    existing_job = None

    cached_job_id = get_cached_job_id(cache_key)
    if cached_job_id:
        existing_job = AnalysisJob.objects.filter(id=cached_job_id).first()

    if existing_job is None:
        existing_job = AnalysisJob.objects.filter(
            cache_key=cache_key,
            status__in=[
                AnalysisJob.Status.DONE,
                AnalysisJob.Status.PENDING,
                AnalysisJob.Status.RUNNING,
            ],
        ).first()

    if existing_job:
        set_cached_job_id(cache_key, str(existing_job.id))
        return Response(
            {
                "job_id": str(existing_job.id),
                "status": existing_job.status,
                "thesis_id": str(thesis.id),
                "total_claims": existing_job.total_claims,
                "cached": True,
            },
            status=http.HTTP_202_ACCEPTED,
        )

    job = create_analysis_job(thesis)
    set_cached_job_id(cache_key, str(job.id))

    # Imported here to avoid a circular import. If the broker is unreachable
    # the request must still succeed, so fall back to running inline.
    try:
        from apps.ledger.tasks import run_analysis_task

        run_analysis_task.apply_async(args=[str(job.id)], retry=False)
    except (ImportError, KombuOperationalError, OSError) as exc:
        logger.warning("Celery enqueue failed (%s); running analysis inline", exc)
        from apps.ledger.services import run_mock_analysis

        run_mock_analysis(job)
        job.refresh_from_db()

    return Response(
        {
            "job_id": str(job.id),
            "status": job.status,
            "thesis_id": str(thesis.id),
            "total_claims": job.total_claims,
        },
        status=http.HTTP_202_ACCEPTED,
    )


@api_view(["GET"])
def job_detail(request: Request, job_id: str) -> Response:
    """Return the persisted analysis job and its evidence rows when available."""
    job = (
        AnalysisJob.objects
        .select_related("thesis__company")
        .prefetch_related("evidence__claim", "evidence__chunk__filing")
        .filter(id=job_id)
        .first()
    )
    if job is None:
        return api_error("not_found", "No job with that id.", http.HTTP_404_NOT_FOUND)

    results = []
    for evidence in job.evidence.all():
        source = None
        if evidence.chunk:
            filing = evidence.chunk.filing
            source = {
                "chunk_id": str(evidence.chunk.id),
                "section": evidence.chunk.section,
                "filing_type": filing.filing_type,
                "accession_number": filing.accession_number,
                "period_end": filing.period_end.isoformat(),
                "filed_at": filing.filed_at.isoformat(),
                "source_url": filing.source_url,
            }

        results.append({
            "claim": {
                "id": str(evidence.claim.id),
                "ordinal": evidence.claim.ordinal,
                "text": evidence.claim.text,
            },
            "evidence": {
                "id": str(evidence.id),
                "status": evidence.status,
                "explanation": evidence.explanation,
                "quote": evidence.quote,
                "similarity": evidence.similarity,
                "source": source,
            },
        })

    return Response({
        "id": str(job.id),
        "thesis_id": str(job.thesis_id),
        "status": job.status,
        "progress": job.progress,
        "total_claims": job.total_claims,
        "error": job.error or None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "results": results,
    })
