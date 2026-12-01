"""Contract + persistence tests for the ledger API (docs/api_contract.md).

Every endpoint is backed by the database; the job tests build real AnalysisJob
and Evidence rows rather than the Day 2 fixtures they used to assert against.
"""

from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.ledger.models import (
    AnalysisJob,
    Chunk,
    Claim,
    Company,
    Evidence,
    Filing,
    Thesis,
)

QUOTE = "Services revenue reached an all-time high for the fiscal year."
CHUNK_TEXT = f"Management discussion follows. {QUOTE} Growth was broad based."

CLAIM_FIELDS = {"id", "ordinal", "text", "origin", "is_approved"}
THESIS_FIELDS = {"id", "company", "text", "status", "claims_error", "claims", "created_at"}
EVIDENCE_FIELDS = {"id", "status", "explanation", "quote", "similarity", "source"}
SOURCE_FIELDS = {
    "chunk_id", "section", "filing_type", "accession_number", "period_end", "filed_at", "source_url",
}
JOB_FIELDS = {
    "id",
    "thesis_id",
    "status",
    "progress",
    "total_claims",
    "error",
    "started_at",
    "finished_at",
    "results",
}

UNKNOWN_UUID = "99999999-9999-4999-8999-999999999999"


@pytest.fixture
def company(db) -> Company:
    return Company.objects.create(ticker="AAPL", name="Apple Inc.", cik="0000320193")


@pytest.fixture
def thesis(company) -> Thesis:
    return Thesis.objects.create(company=company, text="Services outgrow hardware.")


@pytest.fixture
def claims(thesis) -> list[Claim]:
    return [
        Claim.objects.create(thesis=thesis, ordinal=ordinal, text=f"Claim {ordinal}.")
        for ordinal in range(3)
    ]


@pytest.fixture
def finished_job(thesis, claims) -> AnalysisJob:
    """A completed job with one cited verdict and one insufficient-evidence row."""
    filing = Filing.objects.create(
        company=thesis.company,
        filing_type=Filing.FilingType.ANNUAL,
        period_end=date(2024, 9, 30),
        filed_at=date(2024, 10, 30),
        accession_number="0000320193-24-000123",
        source_url="https://example.com/aapl-10k",
        raw_text=CHUNK_TEXT,
    )
    chunk = Chunk.objects.create(
        filing=filing, ordinal=0, section="Item 7", text=CHUNK_TEXT, char_end=len(CHUNK_TEXT)
    )

    job = AnalysisJob.objects.create(
        thesis=thesis,
        status=AnalysisJob.Status.DONE,
        progress=2,
        total_claims=2,
        started_at=timezone.now(),
        finished_at=timezone.now(),
    )
    Evidence.objects.create(
        job=job,
        claim=claims[0],
        status=Evidence.Status.SUPPORTED,
        explanation="Services revenue grew year over year.",
        quote=QUOTE,
        chunk=chunk,
        similarity=0.91,
    )
    Evidence.objects.create(
        job=job,
        claim=claims[1],
        status=Evidence.Status.INSUFFICIENT,
        explanation="No passage addressed this claim.",
    )
    return job


def post_json(client, url, payload=None):
    return client.post(url, payload or {}, content_type="application/json")


# --- companies -------------------------------------------------------------


@pytest.mark.django_db
def test_company_list_returns_seeded_companies(client, company):
    response = client.get(reverse("company-list"))

    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 1
    assert set(results[0]) == {"id", "ticker", "name", "cik", "filing_count"}
    assert results[0]["ticker"] == "AAPL"
    assert results[0]["filing_count"] == 0


@pytest.mark.django_db
def test_company_list_hides_inactive(client, company):
    company.is_active = False
    company.save(update_fields=["is_active"])

    assert client.get(reverse("company-list")).json()["results"] == []


# --- thesis create / read --------------------------------------------------


@pytest.mark.django_db
def test_create_thesis_persists_row(client, company):
    response = post_json(
        client,
        reverse("thesis-create"),
        {"company_id": str(company.id), "text": "Services outgrow hardware."},
    )

    assert response.status_code == 201
    body = response.json()
    assert set(body) == THESIS_FIELDS
    assert body["status"] == "draft"
    assert body["claims"] == []
    assert set(body["company"]) == {"id", "ticker", "name"}

    stored = Thesis.objects.get(id=body["id"])
    assert stored.text == "Services outgrow hardware."
    assert stored.company_id == company.id


@pytest.mark.django_db
def test_create_thesis_rejects_blank_text(client, company):
    response = post_json(
        client, reverse("thesis-create"), {"company_id": str(company.id), "text": "  "}
    )

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["field"] == "text"
    assert Thesis.objects.count() == 0


@pytest.mark.django_db
def test_create_thesis_rejects_text_over_limit(client, company):
    response = post_json(
        client, reverse("thesis-create"), {"company_id": str(company.id), "text": "x" * 5001}
    )

    assert response.status_code == 400
    assert response.json()["error"]["field"] == "text"


@pytest.mark.django_db
def test_create_thesis_unknown_company_is_404(client, company):
    response = post_json(
        client, reverse("thesis-create"), {"company_id": UNKNOWN_UUID, "text": "Anything."}
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.django_db
def test_thesis_detail_returns_persisted_claims(client, thesis, claims):
    response = client.get(reverse("thesis-detail", args=[thesis.id]))

    assert response.status_code == 200
    body = response.json()
    assert set(body) == THESIS_FIELDS
    assert body["id"] == str(thesis.id)
    assert [claim["text"] for claim in body["claims"]] == ["Claim 0.", "Claim 1.", "Claim 2."]
    assert all(set(claim) == CLAIM_FIELDS for claim in body["claims"])


@pytest.mark.django_db
def test_thesis_detail_unknown_id_is_404(client, company):
    response = client.get(reverse("thesis-detail", args=[UNKNOWN_UUID]))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# --- claim generation ------------------------------------------------------


@pytest.mark.django_db
def test_generate_claims_persists_at_most_five(client, thesis):
    response = post_json(client, reverse("claims-generate", args=[thesis.id]))

    # 202: extraction is queued, the client polls the thesis for the result.
    assert response.status_code == 202
    assert set(response.json()) == {"thesis_id", "status", "claims_error", "claims"}

    thesis.refresh_from_db()
    assert thesis.status == Thesis.Status.CLAIMS_GENERATED
    assert 0 < thesis.claims.count() <= Claim.MAX_PER_THESIS
    assert list(thesis.claims.values_list("ordinal", flat=True)) == list(
        range(thesis.claims.count())
    )

    polled = client.get(reverse("thesis-detail", args=[thesis.id])).json()
    assert len(polled["claims"]) == thesis.claims.count()
    assert all(set(claim) == CLAIM_FIELDS for claim in polled["claims"])


@pytest.mark.django_db
def test_generate_claims_twice_conflicts(client, thesis):
    post_json(client, reverse("claims-generate", args=[thesis.id]))
    response = post_json(client, reverse("claims-generate", args=[thesis.id]))

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


@pytest.mark.django_db
def test_generate_claims_force_replaces(client, thesis):
    post_json(client, reverse("claims-generate", args=[thesis.id]))
    old_ids = set(thesis.claims.values_list("id", flat=True))
    assert old_ids

    second = post_json(client, reverse("claims-generate", args=[thesis.id]), {"force": True})

    assert second.status_code == 202
    new_ids = set(thesis.claims.values_list("id", flat=True))
    assert new_ids.isdisjoint(old_ids)
    assert thesis.claims.count() == len(new_ids)


@pytest.mark.django_db
def test_generate_claims_unknown_thesis_is_404(client, company):
    response = post_json(client, reverse("claims-generate", args=[UNKNOWN_UUID]))

    assert response.status_code == 404


# --- claim edit / delete ---------------------------------------------------


@pytest.mark.django_db
def test_patch_claim_persists_text_and_marks_origin_user(client, claims):
    claim = claims[0]
    response = client.patch(
        reverse("claim-detail", args=[claim.id]),
        {"text": "Edited claim."},
        content_type="application/json",
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == CLAIM_FIELDS
    claim.refresh_from_db()
    assert claim.text == "Edited claim."
    assert claim.origin == Claim.Origin.USER


@pytest.mark.django_db
def test_patch_claim_rejects_blank_text(client, claims):
    response = client.patch(
        reverse("claim-detail", args=[claims[0].id]),
        {"text": "   "},
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json()["error"]["field"] == "text"


@pytest.mark.django_db
def test_delete_claim_removes_row(client, claims):
    response = client.delete(reverse("claim-detail", args=[claims[0].id]))

    assert response.status_code == 204
    assert response.content == b""
    assert not Claim.objects.filter(id=claims[0].id).exists()


@pytest.mark.django_db
def test_patch_unknown_claim_is_404(client, company):
    response = client.patch(
        reverse("claim-detail", args=[UNKNOWN_UUID]),
        {"text": "Nope."},
        content_type="application/json",
    )

    assert response.status_code == 404


# --- approval --------------------------------------------------------------


@pytest.mark.django_db
def test_approve_marks_selected_claims_only(client, thesis, claims):
    approved_ids = [str(claims[0].id), str(claims[2].id)]
    response = post_json(
        client, reverse("claims-approve", args=[thesis.id]), {"claim_ids": approved_ids}
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"thesis_id", "status", "approved_claim_ids"}
    assert body["status"] == "approved"
    assert body["approved_claim_ids"] == approved_ids

    thesis.refresh_from_db()
    assert thesis.status == Thesis.Status.APPROVED
    assert set(thesis.claims.filter(is_approved=True).values_list("id", flat=True)) == {
        claims[0].id,
        claims[2].id,
    }


@pytest.mark.django_db
def test_approve_rejects_claim_from_another_thesis(client, thesis, claims, company):
    other = Thesis.objects.create(company=company, text="Other thesis.")
    foreign = Claim.objects.create(thesis=other, ordinal=0, text="Foreign claim.")

    response = post_json(
        client, reverse("claims-approve", args=[thesis.id]), {"claim_ids": [str(foreign.id)]}
    )

    assert response.status_code == 400
    assert response.json()["error"]["field"] == "claim_ids"
    foreign.refresh_from_db()
    assert foreign.is_approved is False


@pytest.mark.django_db
def test_approve_rejects_empty_list(client, thesis, claims):
    response = post_json(client, reverse("claims-approve", args=[thesis.id]), {"claim_ids": []})

    assert response.status_code == 400
    assert response.json()["error"]["field"] == "claim_ids"


# --- upload flow ----------------------------------------------------------


@pytest.mark.django_db
def test_upload_file_persists_to_media_storage(client, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "uploads"
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

    payload = SimpleUploadedFile("sample.txt", b"hello world", content_type="text/plain")
    response = client.post(reverse("upload-file"), {"file": payload}, format="multipart")

    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "sample.txt"
    assert body["size"] == 11
    assert Path(body["path"]).exists()


# --- analyze / job (stubbed until Day 4) -----------------------------------


@pytest.mark.django_db
def test_analyze_requires_an_approved_claim(client, thesis, claims):
    response = post_json(client, reverse("thesis-analyze", args=[thesis.id]))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.django_db
def test_analyze_returns_job_id(client, thesis, claims):
    claims[0].is_approved = True
    claims[0].save(update_fields=["is_approved"])

    response = post_json(client, reverse("thesis-analyze", args=[thesis.id]))

    assert response.status_code == 202
    body = response.json()
    assert set(body) == {"job_id", "status", "thesis_id", "total_claims"}
    # Normally "pending" (queued for a worker). When the broker is unreachable
    # the analysis runs inline, so the job can already be terminal here.
    assert body["status"] in {"pending", "running", "done"}
    assert body["total_claims"] == 1


@pytest.mark.django_db
def test_job_detail_shape_and_citation_rule(client, finished_job):
    response = client.get(reverse("job-detail", args=[finished_job.id]))

    assert response.status_code == 200
    body = response.json()
    assert set(body) == JOB_FIELDS
    assert body["progress"] == body["total_claims"] == len(body["results"])

    for result in body["results"]:
        assert set(result) == {"claim", "evidence"}
        evidence = result["evidence"]
        assert set(evidence) == EVIDENCE_FIELDS
        assert evidence["status"] in {"supported", "contradicted", "insufficient_evidence"}
        if evidence["status"] == "insufficient_evidence":
            assert evidence["source"] is None
        else:
            # Contract rule: any non-insufficient verdict carries a real citation.
            assert set(evidence["source"]) == SOURCE_FIELDS
            assert evidence["quote"]
            # ...traceable to the exact filing on EDGAR.
            assert evidence["source"]["accession_number"] == "0000320193-24-000123"


# --- real analysis: claim mapping, retries, cache ---------------------------


def _approve(*claims_to_approve):
    for claim in claims_to_approve:
        claim.is_approved = True
        claim.save(update_fields=["is_approved"])


@pytest.fixture
def echo_classifier(monkeypatch):
    """Classify by echoing the claim text, and fail if claims are re-extracted."""
    from apps.rag import classification, graph

    def fake_classify(claim_text, company_id, company_ticker):
        return classification.ClassificationResult(
            status="insufficient_evidence", explanation=f"saw: {claim_text}", quote=""
        )

    def extraction_must_not_run(*a, **kw):
        raise AssertionError("analysis re-extracted claims from the thesis")

    monkeypatch.setattr(graph, "classify_claim", fake_classify)
    monkeypatch.setattr("apps.rag.extraction.generate_claims_llm", extraction_must_not_run)


@pytest.mark.django_db
def test_real_analysis_verifies_the_approved_claims(thesis, claims, echo_classifier):
    """Edited, partially approved claims are what get verified, each under its own id."""
    from apps.ledger.services import create_analysis_job, run_real_analysis

    claims[1].text = "Edited claim."
    claims[1].save(update_fields=["text"])
    _approve(claims[1], claims[2])

    job = create_analysis_job(thesis)
    run_real_analysis(job)

    job.refresh_from_db()
    assert job.status == AnalysisJob.Status.DONE
    assert job.progress == 2
    assert {e.claim_id: e.explanation for e in job.evidence.all()} == {
        claims[1].id: "saw: Edited claim.",
        claims[2].id: "saw: Claim 2.",
    }


@pytest.mark.django_db
@pytest.mark.parametrize("reason", ["nli: model absent", "retrieval: unavailable"])
def test_analysis_errors_fail_job_without_writing_verdicts(thesis, claims, monkeypatch, reason):
    from apps.ledger.services import create_analysis_job, run_real_analysis
    from apps.rag import classification, graph

    _approve(claims[0])
    job = create_analysis_job(thesis)
    monkeypatch.setattr(graph, "classify_claim", lambda **kw: classification.ClassificationResult(
        status="insufficient_evidence", explanation="not checked", quote="", error=reason
    ))

    with pytest.raises(RuntimeError, match="Claim verification failed"):
        run_real_analysis(job)

    job.refresh_from_db()
    assert job.status == AnalysisJob.Status.FAILED
    assert reason in job.error
    assert job.evidence.count() == 0


@pytest.mark.django_db
def test_rerunning_a_job_replaces_its_evidence(thesis, claims, echo_classifier):
    """A Celery retry runs the analysis again; it must not duplicate rows."""
    from apps.ledger.services import create_analysis_job, fail_job, run_real_analysis

    _approve(claims[0], claims[1])
    job = create_analysis_job(thesis)

    run_real_analysis(job)
    fail_job(job, "worker lost")  # what the task does before retrying
    run_real_analysis(job)

    job.refresh_from_db()
    assert job.evidence.count() == 2
    assert job.status == AnalysisJob.Status.DONE
    assert job.error == ""


@pytest.mark.django_db
def test_cache_key_tracks_approved_claims_and_pipeline_version(thesis, claims, settings):
    from apps.ledger.services import compute_cache_key

    _approve(claims[0])
    base = compute_cache_key(thesis)
    assert compute_cache_key(thesis) == base  # deterministic

    claims[0].text = "Reworded claim."
    claims[0].save(update_fields=["text"])
    edited = compute_cache_key(thesis)
    assert edited != base

    _approve(claims[1])
    widened = compute_cache_key(thesis)
    assert widened != edited

    settings.PIPELINE_VERSION = "next"
    assert compute_cache_key(thesis) != widened


@pytest.mark.django_db
def test_analyze_after_editing_a_claim_is_not_served_from_cache(
    client, thesis, claims, monkeypatch
):
    """The repeat is cached; once a claim changes, the old verdicts must not come back."""
    # Keep Redis out of it: the job-table lookup is the cache under test.
    monkeypatch.setattr("apps.ledger.views.get_cached_job_id", lambda key: None)
    monkeypatch.setattr("apps.ledger.views.set_cached_job_id", lambda *a, **kw: True)
    _approve(claims[0])
    url = reverse("thesis-analyze", args=[thesis.id])

    first = post_json(client, url).json()
    repeat = post_json(client, url).json()
    assert repeat["job_id"] == first["job_id"]
    assert repeat["cached"] is True

    response = client.patch(
        reverse("claim-detail", args=[claims[0].id]),
        {"text": "Reworded claim."},
        content_type="application/json",
    )
    assert response.status_code == 200

    after_edit = post_json(client, url).json()
    assert after_edit["job_id"] != first["job_id"]
    assert "cached" not in after_edit


# --- claim generation: failure is visible, nothing is substituted -----------


@pytest.fixture
def extraction_fails(monkeypatch):
    """Make the extractor fail the way a timed-out or refused API call does."""
    from apps.rag.extraction import ClaimExtractionError

    def boom(thesis_text, ticker):
        raise ClaimExtractionError("Timeout: request timed out after 60s")

    monkeypatch.setattr("apps.ledger.claim_generation.generate_claims_llm", boom)


@pytest.mark.django_db
def test_generate_claims_records_the_failure_and_writes_nothing(client, thesis, extraction_fails):
    response = post_json(client, reverse("claims-generate", args=[thesis.id]))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "llm_unavailable"

    thesis.refresh_from_db()
    assert thesis.status == Thesis.Status.CLAIMS_FAILED
    assert "timed out" in thesis.claims_error
    assert thesis.claims.count() == 0


@pytest.mark.django_db
def test_a_failure_leaves_existing_claims_alone(client, thesis, claims, extraction_fails):
    """Regenerating and failing must not destroy the claims already reviewed."""
    before = [(c.id, c.text) for c in thesis.claims.order_by("ordinal")]

    response = post_json(client, reverse("claims-generate", args=[thesis.id]), {"force": True})

    assert response.status_code == 503
    assert [(c.id, c.text) for c in thesis.claims.order_by("ordinal")] == before


@pytest.mark.django_db
def test_the_failure_reason_is_in_the_thesis_payload(client, thesis, extraction_fails):
    """The UI reads status and reason from the thesis it polls."""
    post_json(client, reverse("claims-generate", args=[thesis.id]))

    body = client.get(reverse("thesis-detail", args=[thesis.id])).json()

    assert body["status"] == "claims_failed"
    assert "timed out" in body["claims_error"]
    assert body["claims"] == []


@pytest.mark.django_db
def test_a_retry_after_a_failure_succeeds_and_clears_the_reason(client, thesis, monkeypatch):
    """Nothing blocks a second attempt: no claims exist, so force is not needed."""
    from apps.rag.extraction import ClaimExtractionError

    attempts = {"n": 0}

    def flaky(thesis_text, ticker):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise ClaimExtractionError("Error code: 429 - rate limited")
        return ["Services revenue keeps growing.", "Gross margin expands."]

    monkeypatch.setattr("apps.ledger.claim_generation.generate_claims_llm", flaky)

    assert post_json(client, reverse("claims-generate", args=[thesis.id])).status_code == 503
    assert post_json(client, reverse("claims-generate", args=[thesis.id])).status_code == 202

    thesis.refresh_from_db()
    assert thesis.status == Thesis.Status.CLAIMS_GENERATED
    assert thesis.claims_error == ""
    assert [c.text for c in thesis.claims.order_by("ordinal")] == [
        "Services revenue keeps growing.",
        "Gross margin expands.",
    ]


@pytest.mark.django_db
def test_a_retry_with_a_real_worker_is_not_reported_as_the_old_failure(client, thesis, monkeypatch):
    """With a real (non-eager) worker the task has not run when the view answers.

    The previous attempt's claims_failed must not be read back as this one's:
    that told the UI the retry had failed while it was still running.
    """
    thesis.status = Thesis.Status.CLAIMS_FAILED
    thesis.claims_error = "NotFoundError: model: claude-does-not-exist"
    thesis.save()

    queued = []
    monkeypatch.setattr(
        "apps.ledger.tasks.generate_claims_task.apply_async",
        lambda args, retry: queued.append(args),  # enqueued, not run yet
    )

    response = post_json(client, reverse("claims-generate", args=[thesis.id]))

    assert response.status_code == 202
    assert queued == [[str(thesis.id)]]
    body = response.json()
    assert body["status"] == "draft"
    assert body["claims_error"] == ""
    assert body["claims"] == []


@pytest.mark.django_db
def test_a_forced_regenerate_in_flight_does_not_return_the_old_claims(client, thesis, claims, monkeypatch):
    """The previous claims are still in the table until the worker replaces them."""
    thesis.status = Thesis.Status.CLAIMS_GENERATED
    thesis.save()
    monkeypatch.setattr(
        "apps.ledger.tasks.generate_claims_task.apply_async", lambda args, retry: None
    )

    response = post_json(client, reverse("claims-generate", args=[thesis.id]), {"force": True})

    assert response.status_code == 202
    assert response.json()["claims"] == []
    assert thesis.claims.count() == len(claims)  # untouched until the worker runs
