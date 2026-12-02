#!/usr/bin/env python3
"""ThesisLedger evaluation runner.

Scores the real pipeline against labelled claims (see eval/dataset.py):

  retrieval  rank passages for each claim with gold evidence; no LLM, fast
  verify     retrieval + classification per claim (classify_claim)
  e2e        the same through the LangGraph pipeline (run_analysis), in
             thesis-sized batches, checking every verdict comes back under
             the claim it was produced for

Usage:
    python eval/runner.py --stage retrieval
    python eval/runner.py --stage verify --sample 30          # stratified sample
    python eval/runner.py --stage e2e --split test --resume   # continue a run
    python eval/runner.py --stage verify --source human       # the 15 hand-written claims

Reports go to eval/reports/<config>__<stage>__<split>.{json,md}; per-claim rows
are appended to a .partial.jsonl as they finish, so a long LLM run survives an
interruption (--resume skips claims already scored).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval import metrics  # noqa: E402
from eval.dataset import (  # noqa: E402
    DATASET_DIR,
    EvalClaim,
    is_relevant,
    load_claims,
    load_human_claims,
    stratified_sample,
)

REPORT_DIR = ROOT / "eval" / "reports"
CONFIG_DIR = ROOT / "eval" / "configs"
RETRIEVAL_KS = (1, 5, 10)


def setup_django(llm_timeout: float, allow_fallback: bool, ollama_url: str | None) -> None:
    """Boot Django, then pin the settings an eval must not inherit from .env.

    settings.py loads .env with override=True, so environment variables cannot
    change these; they are set on the settings object after setup instead.
    - The paid fallback is off unless asked for: the eval measures the local
      pipeline, and a silent switch of model would make the numbers meaningless.
    - The demo .env may use a timeout of a few seconds to force that fallback;
      a 3B model on CPU needs minutes.
    """
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()
    from django.conf import settings

    settings.LLM_TIMEOUT_SECONDS = llm_timeout
    if ollama_url:  # e.g. a rented GPU from scripts/runpod_ollama.py
        settings.OLLAMA_URL = ollama_url.rstrip("/")
    if not allow_fallback:
        settings.ANTHROPIC_API_KEY = ""
    print(f"LLM: {settings.OLLAMA_MODEL} at {settings.OLLAMA_URL} · timeout {llm_timeout:g}s · "
          f"fallback {'on' if settings.ANTHROPIC_API_KEY else 'off'} · "
          f"temperature {settings.OLLAMA_TEMPERATURE:g}", flush=True)


def apply_verifier_config(cfg: dict) -> None:
    """Point retrieval and the verdict backend at what the config names."""
    from django.conf import settings

    r = cfg.get("retriever", {})
    settings.RETRIEVAL_STRATEGY = r.get("strategy", "dense")
    settings.RETRIEVAL_K = r.get("k", 5)
    # A prefix only matches vectors indexed with the same one; the config names
    # it so a report cannot silently describe a mismatched corpus.
    if "document_prefix" in r:
        settings.EMBED_DOCUMENT_PREFIX = r["document_prefix"]
    if "query_prefix" in r:
        settings.EMBED_QUERY_PREFIX = r["query_prefix"]
    if "pool" in r:
        settings.RETRIEVAL_POOL = r["pool"]

    v = cfg.get("verifier", {})
    settings.VERIFIER_BACKEND = "nli" if v.get("type") == "nli" else "llm"
    for key, setting in (("model_dir", "VERIFIER_MODEL_DIR"), ("onnx_file", "VERIFIER_ONNX_FILE"),
                         ("entail_threshold", "VERIFIER_ENTAIL_THRESHOLD"),
                         ("contradict_threshold", "VERIFIER_CONTRADICT_THRESHOLD")):
        if key in v:
            value = v[key]
            if key == "model_dir" and not Path(value).is_absolute():
                value = str(ROOT / value)
            setattr(settings, setting, value)
    if settings.VERIFIER_BACKEND == "nli":
        print(f"verifier: nli {settings.VERIFIER_MODEL_DIR}/{settings.VERIFIER_ONNX_FILE} "
              f"(entail >= {settings.VERIFIER_ENTAIL_THRESHOLD}, "
              f"contradict >= {settings.VERIFIER_CONTRADICT_THRESHOLD})", flush=True)


def install_precomputed_rerank(cfg: dict, claims: list[EvalClaim]) -> None:
    """Rerank the hybrid candidate union with scores computed offline on a GPU.

    Eval only: lets a reranker's effect on verdicts be measured with the verifier
    unchanged and without running the reranker on this CPU. classify_claim's
    retrieve() is replaced by one that fetches the full RRF union over
    dense[:pool] and lexical[:pool], orders it by the stored score for this claim
    and cuts to k. A candidate with no stored score is an error, not a guess.
    """
    rr = cfg.get("retriever", {}).get("rerank")
    if not rr:
        return
    from apps.ingestion import search
    from apps.rag import classification

    scores: dict[str, dict[str, float]] = {}
    files = [rr["scores"]] if isinstance(rr["scores"], str) else rr["scores"]
    for name in files:
        for line in (ROOT / name).read_text().splitlines():
            row = json.loads(line)
            scores[row["claim_id"]] = row["scores"]
    by_text = {c.text: c.claim_id for c in claims}
    pool = int(rr.get("pool", 30))

    def reranked(company_id: str, query: str, k: int = 5, **_: Any) -> list:
        union = search.retrieve(company_id, query, k=10 ** 6, strategy="hybrid_rrf", pool=pool)
        claim_scores = scores[by_text[query]]
        missing = [str(c.id) for c in union if str(c.id) not in claim_scores]
        if missing:
            raise search.RetrievalUnavailable(f"no rerank score for {len(missing)} candidates")
        return sorted(union, key=lambda c: -claim_scores[str(c.id)])[:k]

    classification.retrieve = reranked
    print(f"rerank: {', '.join(files)} over the pool-{pool} union", flush=True)


def git_revision() -> str:
    try:
        rev = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = subprocess.call(["git", "diff", "--quiet", "HEAD"], cwd=ROOT) != 0
        return rev + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


# --- claim selection -------------------------------------------------------------


def select_claims(cfg: dict, args: argparse.Namespace) -> list[EvalClaim]:
    splits = None if args.split == "all" else [args.split]
    sources = args.source.split(",") if args.source else None
    tickers = [args.ticker] if args.ticker else None

    claims = load_claims([DATASET_DIR / d for d in cfg.get("datasets", [])],
                         splits=splits, sources=sources, tickers=tickers)
    if cfg.get("include_human") and (splits is None or "test" in splits) and (sources is None or "human" in sources):
        claims += [c for c in load_human_claims() if tickers is None or c.ticker.upper() == args.ticker.upper()]

    if args.stage == "retrieval":
        claims = [c for c in claims if c.has_gold_evidence]
    if args.sample:
        claims = stratified_sample(claims, args.sample, seed=args.seed)
    if args.limit:
        claims = claims[: args.limit]
    return claims


# --- corpus -------------------------------------------------------------------------


class Corpus:
    """Chunk texts per company, for relevance judgements and citation checks."""

    def __init__(self, tickers: Sequence[str]):
        from apps.ledger.models import Chunk, Company, Filing

        self.n_filings = Filing.objects.count()
        self.n_chunks = Chunk.objects.count()
        self.company_ids: dict[str, str] = {}
        self.chunks: dict[str, list[tuple[str, str]]] = {}
        self.text_by_id: dict[str, str] = {}
        for company in Company.objects.filter(ticker__in=list(tickers)):
            self.company_ids[company.ticker] = str(company.id)
            rows = list(Chunk.objects.filter(filing__company=company).values_list("id", "text"))
            self.chunks[company.ticker] = [(str(i), t) for i, t in rows]
            self.text_by_id.update({str(i): t for i, t in rows})

    def n_relevant(self, claim: EvalClaim) -> int:
        return sum(is_relevant(t, claim.evidence_patterns) for _, t in self.chunks.get(claim.ticker, []))

    def cites_gold(self, claim: EvalClaim, chunk_id: str | None) -> bool | None:
        """Whether the cited chunk contains the gold evidence; None if unknowable."""
        if not claim.has_gold_evidence or not chunk_id:
            return None
        return is_relevant(self.text_by_id.get(chunk_id, ""), claim.evidence_patterns)


def retrieve(cfg: dict, company_id: str, query: str, k: int) -> list:
    from apps.ingestion.search import retrieve as retrieve_chunks

    return retrieve_chunks(company_id, query, k=k, strategy=cfg["retriever"].get("strategy", "dense"),
                           pool=cfg["retriever"].get("pool"))


# --- stages -------------------------------------------------------------------------


def score_retrieval(claim: EvalClaim, cfg: dict, corpus: Corpus) -> dict:
    started = time.perf_counter()
    k = cfg["retriever"].get("max_k", 10)
    chunks = retrieve(cfg, corpus.company_ids[claim.ticker], claim.text, k)
    relevance = [is_relevant(c.text, claim.evidence_patterns) for c in chunks]
    return {
        "relevance": relevance,
        "n_relevant": corpus.n_relevant(claim),
        "latency_s": time.perf_counter() - started,
    }


def score_verify(claim: EvalClaim, cfg: dict, corpus: Corpus) -> dict:
    from apps.rag.classification import classify_claim

    started = time.perf_counter()
    result = classify_claim(
        claim_text=claim.text,
        company_id=corpus.company_ids[claim.ticker],
        company_ticker=claim.ticker,
        k=cfg["retriever"].get("k", 5),
    )
    latency = time.perf_counter() - started
    if result.error:
        # A placeholder insufficient_evidence, not a judgement: count it as a failure.
        return {"error": result.error, "latency_s": latency}
    return {
        "predicted": result.status,
        "chunk_id": result.chunk_id,
        "quote": result.quote,
        "explanation": result.explanation,
        "cites_gold": corpus.cites_gold(claim, result.chunk_id),
        "backend": result.backend,
        "confidence": result.confidence,
        "scores": result.scores,
        "passages": [
            {**p, "is_relevant": (is_relevant(corpus.text_by_id.get(p["chunk_id"], ""), claim.evidence_patterns)
                                  if claim.has_gold_evidence else None)}
            for p in (result.passages or [])
        ],
        "latency_s": latency,
    }


def score_e2e_batch(batch: list[EvalClaim], cfg: dict, corpus: Corpus) -> list[dict]:
    """One run_analysis call per thesis-sized batch, as a real job would run."""
    from apps.rag.graph import run_analysis

    ticker = batch[0].ticker
    started = time.perf_counter()
    results = run_analysis(
        thesis_id=f"eval-{ticker}",
        claims=[{"id": c.claim_id, "text": c.text} for c in batch],
        company_id=corpus.company_ids[ticker],
        company_ticker=ticker,
    )
    per_claim = (time.perf_counter() - started) / len(batch)
    by_id = {r["claim_id"]: r for r in results}
    rows = []
    for claim in batch:
        r = by_id.get(claim.claim_id)
        if r is None or r["claim_text"] != claim.text:
            rows.append({"error": "verdict missing or attached to a different claim", "latency_s": per_claim})
            continue
        if r.get("error"):
            rows.append({"error": r["error"], "latency_s": per_claim})
            continue
        rows.append({
            "predicted": r["status"],
            "chunk_id": r["chunk_id"],
            "quote": r["quote"],
            "explanation": r["explanation"],
            "cites_gold": corpus.cites_gold(claim, r["chunk_id"]),
            "latency_s": per_claim,
        })
    return rows


# --- summaries ----------------------------------------------------------------------


def with_ci(values: Sequence[float], seed: int) -> dict[str, float]:
    if not values:
        return {"value": 0.0, "ci_low": 0.0, "ci_high": 0.0}
    lo, hi = metrics.mean_ci(values, seed=seed)
    return {"value": sum(values) / len(values), "ci_low": lo, "ci_high": hi}


def summarize_retrieval(claims: list[EvalClaim], rows: list[dict], seed: int) -> dict[str, Any]:
    scored = [(c, r) for c, r in zip(claims, rows) if "error" not in r and r["n_relevant"] > 0]
    per_claim = [metrics.retrieval_scores(r["relevance"], r["n_relevant"], RETRIEVAL_KS) for _, r in scored]
    headline = {}
    for key in ["success@1", "success@5", "success@10", "recall@5", "recall@10", "mrr", "ndcg@10"]:
        headline[key] = with_ci([s[key] for s in per_claim], seed)
    latencies = [r["latency_s"] for _, r in scored]
    return {
        "n_scored": len(scored),
        "n_errors": sum("error" in r for r in rows),
        "n_unretrievable": sum("error" not in r and r["n_relevant"] == 0 for r in rows),
        "metrics": headline,
        "latency_ms": {"p50": 1000 * metrics.percentile(latencies, 50),
                       "p95": 1000 * metrics.percentile(latencies, 95)},
    }


def summarize_verification(claims: list[EvalClaim], rows: list[dict], seed: int) -> dict[str, Any]:
    scored = [(c, r) for c, r in zip(claims, rows) if "error" not in r]
    gold = [c.label for c, _ in scored]
    pred = [r["predicted"] for _, r in scored]
    summary: dict[str, Any] = {"n_scored": len(scored), "n_errors": len(rows) - len(scored)}
    if not scored:
        return summary

    scores = metrics.classification_scores(gold, pred)
    n = len(scored)
    acc_lo, acc_hi = metrics.bootstrap_ci(
        n, lambda idx: sum(gold[i] == pred[i] for i in idx) / len(idx), seed=seed)
    f1_lo, f1_hi = metrics.bootstrap_ci(
        n, lambda idx: metrics.macro_f1([gold[i] for i in idx], [pred[i] for i in idx]), seed=seed)
    summary["accuracy"] = {"value": scores["accuracy"], "ci_low": acc_lo, "ci_high": acc_hi}
    summary["macro_f1"] = {"value": scores["macro_f1"], "ci_low": f1_lo, "ci_high": f1_hi}
    summary["per_class"] = scores["per_class"]
    summary["confusion"] = scores["confusion"]

    cited = [r for _, r in scored if r["predicted"] != "insufficient_evidence"]
    judged = [r["cites_gold"] for r in cited if r["cites_gold"] is not None]
    quote_judged = [is_relevant(r.get("quote", ""), c.evidence_patterns)
                    for c, r in scored if r["predicted"] != "insufficient_evidence"
                    and c.has_gold_evidence and r.get("chunk_id")]
    summary["citation"] = {
        "verdicts_with_citation": len(cited),
        "cites_gold_evidence": sum(judged) / len(judged) if judged else None,
        "n_judged": len(judged),
        "quote_contains_gold_patterns": sum(quote_judged) / len(quote_judged) if quote_judged else None,
        "n_quote_judged": len(quote_judged),
    }
    latencies = [r["latency_s"] for _, r in scored]
    summary["latency_s"] = {"p50": metrics.percentile(latencies, 50), "p95": metrics.percentile(latencies, 95)}

    by_source: dict[str, dict] = {}
    for source in sorted({c.source for c, _ in scored}):
        sub = [(c, r) for c, r in scored if c.source == source]
        s = metrics.classification_scores([c.label for c, _ in sub], [r["predicted"] for _, r in sub])
        by_source[source] = {"n": len(sub), "accuracy": s["accuracy"], "macro_f1": s["macro_f1"]}
    summary["by_source"] = by_source
    return summary


# --- reporting ----------------------------------------------------------------------


def fmt_ci(m: dict[str, float]) -> str:
    return f"{m['value']:.3f} [{m['ci_low']:.3f}, {m['ci_high']:.3f}]"


def render_markdown(meta: dict, summary: dict) -> str:
    lines = [
        f"# Eval report: `{meta['config']}` · {meta['stage']} · split={meta['split']}",
        "",
        f"- Run: {meta['finished_at']} · commit `{meta['git']}` · {meta['n_claims']} claims"
        + (f" (stratified sample, seed {meta['seed']})" if meta.get("sample") else ""),
        f"- Corpus: {meta['corpus']['filings']} filings, {meta['corpus']['chunks']} chunks"
        if meta.get("corpus") else "",
        f"- Config: `{json.dumps(meta['config_body'], sort_keys=True)}`",
        "- Intervals are 95% percentile bootstrap (1,000 resamples).",
        "",
    ]
    if meta["stage"] == "retrieval":
        lines += [f"Scored {summary['n_scored']} claims with gold evidence "
                  f"({summary['n_unretrievable']} unretrievable: evidence split across chunks; "
                  f"{summary['n_errors']} errors).", "",
                  "| Metric | Value [95% CI] |", "|---|---|"]
        lines += [f"| {k} | {fmt_ci(v)} |" for k, v in summary["metrics"].items()]
        lat = summary["latency_ms"]
        lines += [f"| latency p50 / p95 | {lat['p50']:.0f} ms / {lat['p95']:.0f} ms |"]
        return "\n".join(lines) + "\n"

    if not summary.get("n_scored"):
        return "\n".join(lines + ["No claims scored."]) + "\n"
    lines += [f"Scored {summary['n_scored']} claims ({summary['n_errors']} errors).", "",
              "| Metric | Value [95% CI] |", "|---|---|",
              f"| accuracy | {fmt_ci(summary['accuracy'])} |",
              f"| macro-F1 | {fmt_ci(summary['macro_f1'])} |"]
    cit = summary["citation"]
    if cit["cites_gold_evidence"] is not None:
        lines.append(f"| cited chunk holds gold evidence | {cit['cites_gold_evidence']:.3f} "
                     f"(of {cit['n_judged']} judged) |")
    if cit["quote_contains_gold_patterns"] is not None:
        lines.append(f"| quote contains gold patterns | {cit['quote_contains_gold_patterns']:.3f} "
                     f"(of {cit['n_quote_judged']} judged; pattern match, not proof) |")
    lat = summary["latency_s"]
    lines += [f"| latency per claim p50 / p95 | {lat['p50']:.1f} s / {lat['p95']:.1f} s |", "",
              "| Verdict | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
    for v, m in summary["per_class"].items():
        lines.append(f"| {v} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['support']} |")
    lines += ["", "Confusion (rows = gold, columns = predicted):", "",
              "| gold \\ pred | " + " | ".join(metrics.VERDICTS) + " |",
              "|---|" + "---|" * len(metrics.VERDICTS)]
    for g, row in summary["confusion"].items():
        lines.append(f"| {g} | " + " | ".join(str(row[p]) for p in metrics.VERDICTS) + " |")
    lines += ["", "| Source | n | accuracy | macro-F1 |", "|---|---|---|---|"]
    for source, s in summary["by_source"].items():
        lines.append(f"| {source} | {s['n']} | {s['accuracy']:.3f} | {s['macro_f1']:.3f} |")
    return "\n".join(lines) + "\n"


# --- main -----------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=CONFIG_DIR / "baseline.yaml")
    parser.add_argument("--stage", choices=["retrieval", "verify", "e2e"], default="retrieval")
    parser.add_argument("--split", default="test", help="train | dev | test | all")
    parser.add_argument("--source", help="comma-separated: xbrl,text,human")
    parser.add_argument("--ticker")
    parser.add_argument("--sample", type=int, help="stratified sample of N claims")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--resume", action="store_true", help="skip claims already in the partial file")
    parser.add_argument("--llm-timeout", type=float, default=900, help="seconds per LLM call")
    parser.add_argument("--ollama-url", default=os.environ.get("EVAL_OLLAMA_URL"),
                        help="serve embeddings and the LLM from here instead of settings.OLLAMA_URL")
    parser.add_argument("--allow-fallback", action="store_true",
                        help="let a failed Ollama call fall back to the paid provider")
    args = parser.parse_args()

    cfg = yaml.safe_load(args.config.read_text())
    claims = select_claims(cfg, args)
    if not claims:
        print("No claims selected.")
        return 1

    setup_django(args.llm_timeout, args.allow_fallback, args.ollama_url)
    apply_verifier_config(cfg)
    install_precomputed_rerank(cfg, claims)
    corpus = Corpus(sorted({c.ticker for c in claims}))
    missing = sorted({c.ticker for c in claims} - set(corpus.company_ids))
    if missing:
        sys.exit(f"error: no Company rows for {missing}; run seed_companies + ingest_filings")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    # The corpus is part of a result's identity: the same config over a wider
    # corpus is a different measurement, and without this in the name the second
    # run silently overwrites the first and the table starts comparing
    # incomparable rows.
    stem = (f"{cfg['name']}__{args.stage}__{args.split}__c{corpus.n_chunks}"
            + (f"__sample{args.sample}" if args.sample else ""))
    partial_path = REPORT_DIR / f"{stem}.partial.jsonl"
    done: dict[str, dict] = {}
    if args.resume and partial_path.exists():
        for line in partial_path.read_text().splitlines():
            row = json.loads(line)
            done[row["claim_id"]] = row
    elif partial_path.exists():
        partial_path.unlink()

    print(f"{stem}: {len(claims)} claims ({len(done)} already scored)", flush=True)
    started = time.time()

    def record(claim: EvalClaim, row: dict) -> None:
        row = {"claim_id": claim.claim_id, **row}
        done[claim.claim_id] = row
        with partial_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        status = row.get("error") or row.get("predicted") or f"{sum(row.get('relevance', []))} relevant"
        print(f"  [{len(done)}/{len(claims)}] {claim.claim_id}: {status} ({row['latency_s']:.1f}s)", flush=True)

    todo = [c for c in claims if c.claim_id not in done]
    if args.stage == "e2e":
        batches: list[list[EvalClaim]] = []
        for c in todo:
            if batches and batches[-1][0].ticker == c.ticker and len(batches[-1]) < 5:
                batches[-1].append(c)
            else:
                batches.append([c])
        for batch in batches:
            try:
                rows = score_e2e_batch(batch, cfg, corpus)
            except Exception as e:  # noqa: BLE001 - recorded per claim, run continues
                rows = [{"error": f"{type(e).__name__}: {e}", "latency_s": 0.0}] * len(batch)
            for claim, row in zip(batch, rows):
                record(claim, row)
    else:
        scorer = score_retrieval if args.stage == "retrieval" else score_verify
        for claim in todo:
            try:
                row = scorer(claim, cfg, corpus)
            except Exception as e:  # noqa: BLE001
                row = {"error": f"{type(e).__name__}: {e}", "latency_s": 0.0}
            record(claim, row)

    rows = [done[c.claim_id] for c in claims]
    if args.stage == "retrieval":
        summary = summarize_retrieval(claims, rows, args.seed)
    else:
        summary = summarize_verification(claims, rows, args.seed)

    meta = {
        "config": cfg["name"], "config_body": cfg, "stage": args.stage, "split": args.split,
        "source": args.source, "ticker": args.ticker, "sample": args.sample, "seed": args.seed,
        "n_claims": len(claims), "git": git_revision(),
        "corpus": {"filings": corpus.n_filings, "chunks": corpus.n_chunks},
        "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "wall_time_s": round(time.time() - started, 1),
    }
    (REPORT_DIR / f"{stem}.json").write_text(json.dumps(
        {"meta": meta, "summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    markdown = render_markdown(meta, summary)
    (REPORT_DIR / f"{stem}.md").write_text(markdown, encoding="utf-8")
    print("\n" + markdown)
    return 0 if summary.get("n_scored") else 1


if __name__ == "__main__":
    sys.exit(main())
