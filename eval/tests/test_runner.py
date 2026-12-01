"""Summaries and report rendering, exercised on hand-built rows (no Django, no models)."""

from eval import runner
from eval.dataset import EvalClaim


def _claim(i, label, source="xbrl", patterns=("1,000",)):
    return EvalClaim(claim_id=f"c{i}", ticker="AAPL", text=f"claim {i}", label=label,
                     source=source, split="test", evidence_patterns=list(patterns))


def test_retrieval_summary_skips_unretrievable_and_errors():
    claims = [_claim(0, "supported"), _claim(1, "supported"), _claim(2, "contradicted")]
    rows = [
        {"relevance": [False, True] + [False] * 8, "n_relevant": 2, "latency_s": 0.1},
        {"relevance": [False] * 10, "n_relevant": 0, "latency_s": 0.1},  # evidence never chunked whole
        {"error": "boom", "latency_s": 0.0},
    ]

    s = runner.summarize_retrieval(claims, rows, seed=0)

    assert (s["n_scored"], s["n_unretrievable"], s["n_errors"]) == (1, 1, 1)
    assert s["metrics"]["success@1"]["value"] == 0.0
    assert s["metrics"]["success@5"]["value"] == 1.0
    assert s["metrics"]["mrr"]["value"] == 0.5


def test_verification_summary_reports_citation_and_sources():
    claims = [_claim(0, "supported"), _claim(1, "contradicted"),
              _claim(2, "insufficient_evidence", source="human", patterns=())]
    rows = [
        {"predicted": "supported", "chunk_id": "a", "quote": "1,000", "cites_gold": True, "latency_s": 2.0},
        {"predicted": "supported", "chunk_id": "b", "quote": "other", "cites_gold": False, "latency_s": 4.0},
        {"predicted": "insufficient_evidence", "chunk_id": None, "cites_gold": None, "latency_s": 3.0},
    ]

    s = runner.summarize_verification(claims, rows, seed=0)

    assert s["accuracy"]["value"] == 2 / 3
    assert s["confusion"]["contradicted"]["supported"] == 1
    assert s["citation"] == {"verdicts_with_citation": 2, "cites_gold_evidence": 0.5, "n_judged": 2,
                             "quote_contains_gold_patterns": 0.5, "n_quote_judged": 2}
    assert s["by_source"]["human"] == {"n": 1, "accuracy": 1.0, "macro_f1": 1.0}
    assert s["latency_s"]["p50"] == 3.0

    meta = {"config": "baseline", "stage": "verify", "split": "test", "finished_at": "now",
            "git": "abc", "n_claims": 3, "config_body": {}, "sample": None, "seed": 0}
    md = runner.render_markdown(meta, s)
    assert "| macro-F1 |" in md and "| contradicted | 1 | 0 | 0 |" in md


def test_verification_summary_with_only_errors():
    s = runner.summarize_verification([_claim(0, "supported")], [{"error": "x", "latency_s": 0}], seed=0)

    assert s == {"n_scored": 0, "n_errors": 1}
