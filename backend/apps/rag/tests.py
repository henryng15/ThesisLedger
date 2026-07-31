"""Tests for the citation-integrity rule.

A verdict other than insufficient_evidence must carry a quote found verbatim in
a retrieved chunk. This is the product's core guarantee, so it gets a test that
fails loudly rather than a comment.
"""

from types import SimpleNamespace

import pytest

from apps.rag import classification


class FakeChunk(SimpleNamespace):
    pass


CHUNK = FakeChunk(id="11111111-1111-4111-8111-111111111111", text="Services revenue grew 14% this year.", section="Item 7")


def _patch(monkeypatch, llm_json: str, backend: str = "ollama"):
    """Stub retrieval and the LLM gateway, leaving the citation rule real."""
    monkeypatch.setattr(classification, "search_chunks_real", lambda *a, **kw: [CHUNK])
    monkeypatch.setattr(
        classification, "complete_json", lambda *a, **kw: (llm_json, backend)
    )


def test_verbatim_quote_is_kept_and_cited(monkeypatch):
    _patch(monkeypatch, '{"status":"supported","explanation":"ok","quote":"Services revenue grew 14%"}')

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "supported"
    assert result.chunk_id == CHUNK.id


def test_supported_without_a_quote_is_downgraded(monkeypatch):
    """The model asserting support with no citation must not stand."""
    _patch(monkeypatch, '{"status":"supported","explanation":"looks right","quote":""}')

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "insufficient_evidence"
    assert result.quote == ""
    assert result.chunk_id is None


def test_quote_absent_from_sources_is_downgraded(monkeypatch):
    """A fabricated quote must not become a citation."""
    _patch(monkeypatch, '{"status":"contradicted","explanation":"x","quote":"Revenue fell sharply"}')

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "insufficient_evidence"
    assert result.chunk_id is None


@pytest.mark.parametrize("payload", ['not json at all', '{"status":"maybe"}', '[]'])
def test_unparseable_or_unknown_status_falls_back_safely(monkeypatch, payload):
    _patch(monkeypatch, payload)

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "insufficient_evidence"


# --- claim extraction parsing ----------------------------------------------

from apps.rag.extraction import _parse_claims  # noqa: E402


@pytest.mark.parametrize(
    "payload,expected",
    [
        ('{"claims":[{"text":"A"},{"text":"B"}]}', ["A", "B"]),
        ('{"claims":["A","B"]}', ["A", "B"]),          # bare strings
        ('["A","B"]', ["A", "B"]),                      # no wrapper key
        ('{"items":[{"claim":"A"}]}', ["A"]),           # alternate keys
        ('{"claims":[{"text":"  A  "},{"text":""}]}', ["A"]),  # trimmed, blanks dropped
    ],
)
def test_parse_claims_accepts_the_shapes_a_small_model_emits(payload, expected):
    assert _parse_claims(payload) == expected


@pytest.mark.parametrize("payload", ["not json", "42", '{"claims":"nope"}'])
def test_parse_claims_returns_empty_on_junk(payload):
    assert _parse_claims(payload) == []


def test_parse_claims_caps_at_five():
    payload = '{"claims":[' + ",".join(f'{{"text":"c{i}"}}' for i in range(9)) + "]}"
    assert len(_parse_claims(payload)) == 5


def test_quote_matches_across_table_newlines(monkeypatch):
    """Filing tables carry newlines between cells; a real quote must still match."""
    table_chunk = FakeChunk(
        id="22222222-2222-4222-8222-222222222222",
        text="Gross margin percentage:\nProducts\n36.8\n%\nServices\n75.4\n%",
        section="Item 7",
    )
    monkeypatch.setattr(classification, "search_chunks_real", lambda *a, **kw: [table_chunk])
    monkeypatch.setattr(
        classification,
        "complete_json",
        lambda *a, **kw: ('{"status":"supported","explanation":"ok","quote":"Products 36.8 % Services 75.4 %"}', "anthropic"),
    )

    result = classification.classify_claim("Services margin is higher.", "cid", "AAPL")

    assert result.status == "supported"
    assert result.chunk_id == table_chunk.id


def test_normalizing_does_not_admit_a_fabricated_quote(monkeypatch):
    """Collapsing whitespace must not weaken the guarantee itself."""
    _patch(monkeypatch, '{"status":"supported","explanation":"x","quote":"Services revenue fell 40%"}')

    result = classification.classify_claim("Services fell.", "cid", "AAPL")

    assert result.status == "insufficient_evidence"
    assert "quote not found" in result.explanation
