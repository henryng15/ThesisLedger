"""Tests for the ingestion pipeline.

Ports the coverage that used to live in apps/ledger/tests_day5.py and
tests_day67.py, which tested the parallel implementation removed during the
branch merge.
"""

from datetime import date

import pytest

from apps.ingestion import embeddings as embeddings_module
from apps.ingestion.chunker import chunk_text
from apps.ingestion.cleaner import clean_filing_html, detect_filing_type
from apps.ingestion.pipeline import IngestionError, ingest_filing
from apps.ledger.models import Company, Filing

FILING_TEXT = "Alpha paragraph about revenue.\n\nBeta paragraph about margin.\n\nGamma paragraph."


class DummyResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("bad request")

    def json(self):
        return self._payload


@pytest.fixture
def company(db):
    return Company.objects.create(ticker="AAPL", name="Apple Inc.", cik="0000320193")


def test_chunk_text_is_deterministic():
    first = [c.text for c in chunk_text(FILING_TEXT)]
    second = [c.text for c in chunk_text(FILING_TEXT)]
    assert first == second
    assert all(first)


def test_chunk_text_yields_single_chunk_below_minimum_size():
    chunks = list(chunk_text("Short filing text."))
    assert len(chunks) == 1
    assert chunks[0].ordinal == 0


def test_clean_filing_html_strips_markup():
    cleaned = clean_filing_html("<html><body><p>Revenue grew</p><script>x=1</script></body></html>")
    assert "Revenue grew" in cleaned
    assert "<p>" not in cleaned
    assert "x=1" not in cleaned


def test_detect_filing_type_recognises_annual_report():
    assert detect_filing_type("ANNUAL REPORT PURSUANT TO SECTION 13 FORM 10-K") == "10-K"


def test_ingest_filing_creates_filing_and_chunks(company):
    filing = ingest_filing(
        company,
        filing_type=Filing.FilingType.ANNUAL,
        period_end=date(2024, 9, 30),
        filed_at=date(2024, 10, 30),
        accession_number="0001",
        source_url="https://example.com/10k",
        raw_text=FILING_TEXT,
    )

    assert filing.raw_text == FILING_TEXT
    assert filing.chunks.count() >= 1
    assert filing.ingested_at is not None


def test_ingest_filing_rejects_text_with_no_chunks(company):
    with pytest.raises(IngestionError):
        ingest_filing(
            company,
            filing_type=Filing.FilingType.ANNUAL,
            period_end=date(2024, 9, 30),
            filed_at=date(2024, 10, 30),
            accession_number="0002",
            source_url="https://example.com/10k-2",
            raw_text="   ",
        )

    assert Filing.objects.filter(accession_number="0002").count() == 0


def test_get_embedding_parses_payload(monkeypatch):
    """/api/embed answers with a list of vectors even for a single input."""
    monkeypatch.setattr(
        embeddings_module.httpx, "post",
        lambda *a, **kw: DummyResponse({"embeddings": [[0.1, 0.2, 0.3]]}),
    )
    assert embeddings_module.get_embedding("hello") == [0.1, 0.2, 0.3]


def test_get_embedding_raises_on_unexpected_payload(monkeypatch):
    monkeypatch.setattr(
        embeddings_module.httpx, "post", lambda *a, **kw: DummyResponse({"unexpected": True})
    )
    with pytest.raises(ValueError):
        embeddings_module.get_embedding("hello")


# --- lexical and hybrid retrieval -------------------------------------------

from types import SimpleNamespace  # noqa: E402

from apps.ingestion import search  # noqa: E402
from apps.ledger.lexical import lexical_query_terms, normalize_for_lexical  # noqa: E402


def test_normalisation_splits_numbers_the_way_postgres_splits_table_cells():
    """A claim saying $416.2 billion must share a token with a cell of 416,161."""
    claim = set(normalize_for_lexical("Apple reported revenue of $416.2 billion.").lower().split())
    cell = set(normalize_for_lexical("Total net sales $ 416,161 6 %").lower().split())

    assert "416" in claim and "416" in cell
    assert claim & cell


def test_query_terms_are_or_ed():
    """plainto_tsquery would AND every term; no twelve-word claim survives that."""
    assert lexical_query_terms("Apple's revenue grew 14%") == "apple | s | revenue | grew | 14"
    assert lexical_query_terms("...") == ""


def _chunk(cid):
    return SimpleNamespace(id=cid)


def test_rrf_rewards_chunks_both_rankings_agree_on():
    dense = [_chunk("a"), _chunk("b"), _chunk("c")]
    lexical = [_chunk("c"), _chunk("d"), _chunk("a")]

    fused = search.reciprocal_rank_fusion([dense, lexical])

    # "a" is 1st and 3rd, "c" is 3rd and 1st: both beat items in one list only.
    assert {c.id for c in fused[:2]} == {"a", "c"}
    assert {c.id for c in fused} == {"a", "b", "c", "d"}
    assert fused[0].rrf_score > fused[-1].rrf_score


def test_retrieve_rejects_an_unknown_strategy():
    with pytest.raises(ValueError, match="unknown retrieval strategy"):
        search.retrieve("cid", "query", strategy="magic")


# --- embedding batching and prefixes ----------------------------------------

from apps.ingestion import embeddings  # noqa: E402


def test_embed_texts_batches_and_applies_the_prefix(monkeypatch, settings):
    settings.EMBED_BATCH_SIZE = 2
    calls = []

    class FakeResponse:
        def __init__(self, n):
            self.n = n

        def raise_for_status(self):
            pass

        def json(self):
            return {"embeddings": [[0.1] * 768] * self.n}

    def fake_post(url, *, json, headers, timeout):
        calls.append(json["input"])
        return FakeResponse(len(json["input"]))

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)

    vectors = embeddings.embed_texts(["a", "b", "c"], prefix="search_document: ")

    assert len(vectors) == 3
    assert calls == [["search_document: a", "search_document: b"], ["search_document: c"]]


def test_embed_texts_rejects_a_short_reply(monkeypatch):
    """A reply with fewer vectors than inputs would silently misalign chunks."""

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"embeddings": [[0.1] * 768]}

    monkeypatch.setattr(embeddings.httpx, "post", lambda *a, **kw: FakeResponse())

    with pytest.raises(ValueError, match="Invalid embedding response"):
        embeddings.embed_texts(["a", "b"])


def test_embed_texts_with_no_input_makes_no_request(monkeypatch):
    monkeypatch.setattr(embeddings.httpx, "post", lambda *a, **kw: pytest.fail("called Ollama"))

    assert embeddings.embed_texts([]) == []


# --- ingestion metadata ------------------------------------------------------

import json as _json  # noqa: E402
from datetime import date as _date  # noqa: E402

from django.core.management import call_command  # noqa: E402

from apps.ledger.models import Filing as _Filing  # noqa: E402

FILING_HTML = "<html><body><p>" + ("Item 7. Management discussion of results. " * 60) + "</p></body></html>"


def _write_filing(root, ticker, stem, meta):
    company_dir = root / ticker
    company_dir.mkdir(parents=True, exist_ok=True)
    (company_dir / f"{stem}.htm").write_text(FILING_HTML, encoding="utf-8")
    if meta is not None:
        (company_dir / f"{stem}.meta.json").write_text(_json.dumps(meta), encoding="utf-8")


@pytest.mark.django_db
def test_ingest_uses_the_real_metadata_from_the_sidecar(tmp_path, company):
    """Accession, period and URL must come from EDGAR, not from a filename."""
    _write_filing(tmp_path, company.ticker, "10k_2025", {
        "ticker": company.ticker, "cik": company.cik, "form": "10-K",
        "accession_number": "0000320193-25-000079", "period_end": "2025-09-27",
        "filed_at": "2025-10-31", "source_url": "https://www.sec.gov/Archives/aapl.htm",
    })

    call_command("ingest_filings", data_dir=str(tmp_path))

    filing = _Filing.objects.get(company=company)
    assert filing.accession_number == "0000320193-25-000079"
    assert filing.period_end == _date(2025, 9, 27)
    assert filing.filed_at == _date(2025, 10, 31)
    assert filing.source_url.startswith("https://www.sec.gov/")


@pytest.mark.django_db
def test_three_quarters_of_one_year_are_separate_filings(tmp_path, company):
    """Identity is (company, form, period); a year alone would collapse the 10-Qs."""
    for month, day in ((3, 29), (6, 28), (9, 27)):
        _write_filing(tmp_path, company.ticker, f"10q_2025-{month:02d}-{day:02d}", {
            "ticker": company.ticker, "cik": company.cik, "form": "10-Q",
            "accession_number": f"0000320193-25-0000{month}", "period_end": f"2025-{month:02d}-{day:02d}",
            "filed_at": f"2025-{month:02d}-{day:02d}", "source_url": f"https://sec.gov/q{month}.htm",
        })

    call_command("ingest_filings", data_dir=str(tmp_path))

    quarters = _Filing.objects.filter(company=company, filing_type="10-Q")
    assert quarters.count() == 3
    assert sorted(f.period_end.month for f in quarters) == [3, 6, 9]


@pytest.mark.django_db
def test_a_filing_without_a_sidecar_still_ingests_and_warns(tmp_path, company, capsys):
    _write_filing(tmp_path, company.ticker, "10k_2024", None)

    call_command("ingest_filings", data_dir=str(tmp_path))

    assert _Filing.objects.filter(company=company).count() == 1
    assert "no .meta.json" in capsys.readouterr().out


@pytest.mark.django_db
def test_form_filter_holds_the_corpus_fixed(tmp_path, company):
    """An experiment changing one variable must be able to keep the corpus still."""
    _write_filing(tmp_path, company.ticker, "10k_2025", {
        "ticker": company.ticker, "cik": company.cik, "form": "10-K",
        "accession_number": "a-1", "period_end": "2025-09-27",
        "filed_at": "2025-10-31", "source_url": "https://sec.gov/k.htm",
    })
    _write_filing(tmp_path, company.ticker, "10q_2026-03-28", {
        "ticker": company.ticker, "cik": company.cik, "form": "10-Q",
        "accession_number": "a-2", "period_end": "2026-03-28",
        "filed_at": "2026-05-01", "source_url": "https://sec.gov/q.htm",
    })

    call_command("ingest_filings", data_dir=str(tmp_path), form="10-K")

    assert [f.filing_type for f in _Filing.objects.filter(company=company)] == ["10-K"]
