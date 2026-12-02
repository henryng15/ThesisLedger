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


@pytest.fixture(autouse=True)
def llm_verdict_backend(settings):
    """Pin the verdict path these tests exercise.

    The app's default is the NLI verifier, so without this the LLM citation
    tests never reach the code they assert on - and two of them would load the
    real ONNX model and pass for the wrong reason. The NLI tests below set it
    back to "nli" themselves.
    """
    settings.VERIFIER_BACKEND = "llm"


def _patch(monkeypatch, llm_json: str, backend: str = "ollama"):
    """Stub retrieval and the LLM gateway, leaving the citation rule real."""
    monkeypatch.setattr(classification, "retrieve", lambda *a, **kw: [CHUNK])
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
    monkeypatch.setattr(classification, "retrieve", lambda *a, **kw: [table_chunk])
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


# --- retrieval failure and similarity ---------------------------------------

from apps.ingestion import search  # noqa: E402
from apps.rag import graph  # noqa: E402


def test_retrieval_failure_yields_insufficient_evidence(monkeypatch):
    """No ranked passages means no verdict, and the LLM is never asked."""

    def unavailable(*a, **kw):
        raise search.RetrievalUnavailable("ollama down")

    def llm_must_not_run(*a, **kw):
        raise AssertionError("classifier ran without retrieved evidence")

    monkeypatch.setattr(classification, "retrieve", unavailable)
    monkeypatch.setattr(classification, "complete_json", llm_must_not_run)

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "insufficient_evidence"
    assert "Retrieval unavailable" in result.explanation
    assert result.chunk_id is None


def test_search_raises_instead_of_returning_unranked_chunks(monkeypatch):
    """An embedding failure must surface, not degrade to 'the first k chunks'."""

    def embed_fails(*a, **kw):
        raise ConnectionError("connection refused")

    monkeypatch.setattr("apps.ingestion.embeddings.get_embedding", embed_fails)

    with pytest.raises(search.RetrievalUnavailable):
        search.search_chunks_real("cid", "Services grew.", k=5)


def test_cited_chunk_similarity_is_reported(monkeypatch):
    near = FakeChunk(id=CHUNK.id, text=CHUNK.text, section="Item 7", distance=0.25)
    monkeypatch.setattr(classification, "retrieve", lambda *a, **kw: [near])
    monkeypatch.setattr(
        classification,
        "complete_json",
        lambda *a, **kw: ('{"status":"supported","explanation":"ok","quote":"Services revenue grew 14%"}', "ollama"),
    )

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.similarity == pytest.approx(0.75)


# --- analysis graph ----------------------------------------------------------


def test_graph_verifies_the_claims_it_is_given(monkeypatch):
    """Each result carries the id of the claim it verifies; nothing is re-extracted."""
    seen = []

    def fake_classify(claim_text, company_id, company_ticker):
        seen.append(claim_text)
        return classification.ClassificationResult(
            status="insufficient_evidence", explanation=f"saw: {claim_text}", quote=""
        )

    def extraction_must_not_run(*a, **kw):
        raise AssertionError("analysis re-extracted claims from the thesis")

    monkeypatch.setattr(graph, "classify_claim", fake_classify)
    monkeypatch.setattr("apps.rag.extraction.generate_claims_llm", extraction_must_not_run)

    claims = [{"id": "c-2", "text": "Edited claim."}, {"id": "c-3", "text": "Third claim."}]
    results = graph.run_analysis("t-1", claims, "cid", "AAPL")

    assert seen == ["Edited claim.", "Third claim."]
    assert [(r["claim_id"], r["explanation"]) for r in results] == [
        ("c-2", "saw: Edited claim."),
        ("c-3", "saw: Third claim."),
    ]


def test_graph_with_no_claims_returns_no_results(monkeypatch):
    monkeypatch.setattr(graph, "classify_claim", lambda **kw: pytest.fail("nothing to classify"))

    assert graph.run_analysis("t-1", [], "cid", "AAPL") == []


def test_llm_failure_is_marked_as_an_error_not_a_verdict(monkeypatch):
    """A timeout must be distinguishable from a real insufficient_evidence judgement."""

    def llm_down(*a, **kw):
        raise RuntimeError("Ollama failed (no response in 5s)")

    monkeypatch.setattr(classification, "retrieve", lambda *a, **kw: [CHUNK])
    monkeypatch.setattr(classification, "complete_json", llm_down)

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "insufficient_evidence"
    assert result.error and "no response" in result.error


def test_real_verdict_has_no_error_and_records_backend(monkeypatch):
    _patch(monkeypatch, '{"status":"insufficient_evidence","explanation":"not addressed","quote":""}')

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.error is None
    assert result.backend == "ollama"


# --- NLI verifier backend ----------------------------------------------------

import numpy as np  # noqa: E402

from apps.rag import verifier  # noqa: E402


class FakeNLI:
    """Scores a premise by keyword: 'grew' entails, 'fell' contradicts."""

    def probabilities(self, premises, hypothesis, batch_size=8):
        rows = []
        for p in premises:
            if "grew" in p:
                rows.append([0.9, 0.05, 0.05])
            elif "fell" in p:
                rows.append([0.05, 0.05, 0.9])
            else:
                rows.append([0.1, 0.8, 0.1])
        return np.array(rows)


def test_decide_cites_the_entailing_passage_with_a_verbatim_quote(monkeypatch, settings):
    settings.VERIFIER_ENTAIL_THRESHOLD = settings.VERIFIER_CONTRADICT_THRESHOLD = 0.5
    monkeypatch.setattr(verifier, "get_verifier", lambda: FakeNLI())
    chunks = [FakeChunk(id="a", text="Unrelated text. More of it."),
              FakeChunk(id="b", text="Intro sentence here. Services revenue grew 14%.\n" + "context " * 100)]

    v = verifier.decide("Services grew.", chunks)

    assert v.status == "supported" and v.chunk.id == "b"
    assert v.quote == chunks[1].text and "grew" in v.quote


def test_decide_abstains_below_threshold(monkeypatch, settings):
    settings.VERIFIER_ENTAIL_THRESHOLD = settings.VERIFIER_CONTRADICT_THRESHOLD = 0.95
    monkeypatch.setattr(verifier, "get_verifier", lambda: FakeNLI())

    v = verifier.decide("Services grew.", [FakeChunk(id="a", text="Services revenue grew 14%.")])

    assert v.status == "insufficient_evidence" and v.chunk is None and v.quote == ""


def test_display_temperature_changes_confidence_not_verdict(monkeypatch, settings):
    settings.VERIFIER_ENTAIL_THRESHOLD = settings.VERIFIER_CONTRADICT_THRESHOLD = 0.5
    monkeypatch.setattr(verifier, "get_verifier", lambda: FakeNLI())
    chunks = [FakeChunk(id="a", text="Unrelated text."), FakeChunk(id="b", text="Services revenue grew 14%.")]

    settings.VERIFIER_DISPLAY_TEMPERATURE = 1.0
    raw = verifier.decide("Services grew.", chunks)
    settings.VERIFIER_DISPLAY_TEMPERATURE = 2.0
    scaled = verifier.decide("Services grew.", chunks)

    assert (scaled.status, scaled.chunk.id, scaled.p_entail) == (raw.status, raw.chunk.id, raw.p_entail)
    assert raw.confidence == pytest.approx(0.9)
    # p ** (1/T) renormalised: 0.9**0.5 / (0.9**0.5 + 2 * 0.05**0.5)
    assert scaled.confidence == pytest.approx(0.9 ** 0.5 / (0.9 ** 0.5 + 2 * 0.05 ** 0.5))


def test_classify_claim_uses_nli_backend_when_configured(monkeypatch, settings):
    settings.VERIFIER_BACKEND = "nli"
    settings.VERIFIER_ENTAIL_THRESHOLD = settings.VERIFIER_CONTRADICT_THRESHOLD = 0.5
    fell = FakeChunk(id="c", text="Services revenue fell 3% in the year.", section="Item 7", distance=0.3)
    monkeypatch.setattr(classification, "retrieve", lambda *a, **kw: [fell])
    monkeypatch.setattr(verifier, "get_verifier", lambda: FakeNLI())
    monkeypatch.setattr(classification, "complete_json", lambda *a, **kw: pytest.fail("LLM was called"))

    result = classification.classify_claim("Services grew.", "cid", "AAPL")

    assert result.status == "contradicted" and result.backend == "nli"
    assert result.chunk_id == "c" and result.similarity == pytest.approx(0.7)
    assert result.scores["p_contradict"] == pytest.approx(0.9)


# --- claim extraction: Anthropic only, no substituted claims ----------------

from apps.core import llm as llm_module  # noqa: E402
from apps.rag import extraction  # noqa: E402


class FakeAnthropicMessage:
    def __init__(self, text: str, stop_reason: str = "end_turn"):
        self.content = [SimpleNamespace(type="text", text=text)]
        self.stop_reason = stop_reason


def fake_anthropic(monkeypatch, settings, *, reply=None, error=None, stop_reason="end_turn"):
    """Stand in for the Anthropic SDK and record the kwargs it was called with."""
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    calls = {}

    def create(**kwargs):
        calls.update(kwargs)
        if error is not None:
            raise error
        return FakeAnthropicMessage(reply, stop_reason)

    class FakeClient:
        def __init__(self, api_key=None, timeout=None):
            calls["api_key"] = api_key
            calls["timeout"] = timeout
            self.messages = SimpleNamespace(create=create)

    monkeypatch.setitem(
        __import__("sys").modules, "anthropic", SimpleNamespace(Anthropic=FakeClient)
    )
    return calls


def test_claim_extraction_uses_the_configured_haiku_model(monkeypatch, settings):
    settings.CLAIM_EXTRACTION_MODEL = "claude-haiku-5-5"
    settings.CLAIM_EXTRACTION_TIMEOUT_SECONDS = 42.0
    calls = fake_anthropic(
        monkeypatch, settings,
        reply='{"claims":[{"text":"Services revenue keeps growing."},{"text":"Gross margin expands."}]}',
    )

    claims = extraction.generate_claims_llm("Services lift profitability.", "AAPL")

    assert claims == ["Services revenue keeps growing.", "Gross margin expands."]
    assert calls["model"] == "claude-haiku-5-5"
    assert calls["timeout"] == 42.0
    assert calls["api_key"] == "sk-ant-test"


def test_claim_extraction_honours_a_model_override(monkeypatch, settings):
    settings.CLAIM_EXTRACTION_MODEL = "claude-sonnet-5-5"
    calls = fake_anthropic(monkeypatch, settings, reply='{"claims":["A claim."]}')

    extraction.generate_claims_llm("A thesis.", "AAPL")

    assert calls["model"] == "claude-sonnet-5-5"


def test_claim_extraction_does_not_touch_ollama(monkeypatch, settings):
    """The verifier still runs locally; this step must not depend on Ollama."""
    fake_anthropic(monkeypatch, settings, reply='{"claims":["A claim."]}')
    monkeypatch.setattr(
        llm_module, "_call_ollama", lambda *a, **kw: pytest.fail("extraction called Ollama")
    )

    assert extraction.generate_claims_llm("A thesis.", "AAPL") == ["A claim."]


def test_claim_extraction_without_a_key_fails_loudly(monkeypatch, settings):
    settings.ANTHROPIC_API_KEY = ""

    with pytest.raises(extraction.ClaimExtractionError, match="ANTHROPIC_API_KEY"):
        extraction.generate_claims_llm("A thesis.", "AAPL")


@pytest.mark.parametrize(
    "error",
    [TimeoutError("request timed out"), RuntimeError("Error code: 429 - rate limited")],
)
def test_claim_extraction_surfaces_api_failures(monkeypatch, settings, error):
    fake_anthropic(monkeypatch, settings, error=error)

    with pytest.raises(extraction.ClaimExtractionError) as excinfo:
        extraction.generate_claims_llm("A thesis.", "AAPL")

    assert str(error) in str(excinfo.value)


@pytest.mark.parametrize("reply", ["not json", '{"claims":[]}', '{"other":1}'])
def test_claim_extraction_refuses_to_invent_claims_from_junk(monkeypatch, settings, reply):
    """An unparseable reply is a failure, not an excuse to write sample claims."""
    fake_anthropic(monkeypatch, settings, reply=reply)

    with pytest.raises(extraction.ClaimExtractionError, match="no parseable claims"):
        extraction.generate_claims_llm("A thesis.", "AAPL")


def test_a_refusal_is_a_failure(monkeypatch, settings):
    fake_anthropic(monkeypatch, settings, reply="", stop_reason="refusal")

    with pytest.raises(extraction.ClaimExtractionError):
        extraction.generate_claims_llm("A thesis.", "AAPL")
