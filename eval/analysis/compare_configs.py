"""One table for several verify reports on the same split and corpus.

    python eval/analysis/compare_configs.py dev c3281 hybrid hybrid_newv rerank_bge-base rerank_bge-base_newv

The first config is the reference for paired flips. Refuses to compare reports
with errors (error rows are dropped by the runner, so they would silently shrink
one side) or with different claim sets.

Columns: success@5 on claims with gold evidence; accuracy; macro-F1 [95% CI];
per-class F1; committed verdicts; paired flips vs the reference with the exact
two-sided sign test; "cites gold" = share of committed verdicts on claims with
gold patterns whose cited chunk holds them; "right+gold" = correct verdict AND
cited chunk holds the gold patterns, over claims with gold. Gold is a string
match, so the last two are proxies: a passage without the exact figure can still
be valid evidence.
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from eval.analyze import binom_two_sided, claims_by_id  # noqa: E402
from eval.metrics import classification_scores  # noqa: E402

split, tag, *configs = sys.argv[1:]
claims = claims_by_id()
reports = {}
for c in configs:
    rep = json.loads((ROOT / f"eval/reports/{c}__verify__{split}__{tag}.json").read_text())
    errors = rep["summary"].get("n_errors", 0)
    if errors:
        sys.exit(f"{c}: {errors} error rows; refusing to compare")
    reports[c] = {r["claim_id"]: r for r in rep["rows"]}
ids = sorted(reports[configs[0]])
assert all(sorted(r) == ids for r in reports.values()), "different claim sets"
ref = reports[configs[0]]
gold_ids = [i for i in ids if claims[i].has_gold_evidence]

print(f"## {split} · {tag} · {len(ids)} claims ({len(gold_ids)} with gold evidence) · reference {configs[0]}")
print(f"{'config':<24} {'S@5':>5} {'acc':>5} {'macro-F1 [CI]':>20} {'F1 sup/con/nei':>16} {'commit':>6} "
      f"{'fix/brk (p)':>13} {'cites gold':>10} {'right+gold':>10} {'p50 s':>6}")
for c in configs:
    rows = reports[c]
    rep = json.loads((ROOT / f"eval/reports/{c}__verify__{split}__{tag}.json").read_text())["summary"]
    gold = [claims[i].label for i in ids]; pred = [rows[i]["predicted"] for i in ids]
    s = classification_scores(gold, pred)
    f1 = "/".join(f"{s['per_class'][v]['f1']:.2f}" for v in ("supported", "contradicted", "insufficient_evidence"))
    s5 = sum(any(p["is_relevant"] for p in rows[i]["passages"]) for i in gold_ids) / len(gold_ids)
    fixed = sum(ref[i]["predicted"] != claims[i].label and rows[i]["predicted"] == claims[i].label for i in ids)
    broken = sum(ref[i]["predicted"] == claims[i].label and rows[i]["predicted"] != claims[i].label for i in ids)
    cited = [i for i in gold_ids if rows[i]["predicted"] != "insufficient_evidence" and rows[i].get("chunk_id")]

    def holds(i):
        return any(p["chunk_id"] == rows[i]["chunk_id"] and p["is_relevant"] for p in rows[i]["passages"])
    cites = sum(holds(i) for i in cited) / len(cited) if cited else float("nan")
    right_gold = sum(rows[i]["predicted"] == claims[i].label and bool(rows[i].get("chunk_id")) and holds(i)
                     for i in gold_ids)
    ci = rep["macro_f1"]
    flips = "—" if c == configs[0] else f"{fixed}/{broken} ({binom_two_sided(fixed, fixed + broken):.2f})"
    print(f"{c:<24} {s5:>5.2f} {s['accuracy']:>5.3f} {ci['value']:>7.3f} [{ci['ci_low']:.2f},{ci['ci_high']:.2f}] "
          f"{f1:>16} {sum(p != 'insufficient_evidence' for p in pred):>6} {flips:>13} {cites:>10.2f} "
          f"{right_gold:>4}/{len(gold_ids):<5} {rep['latency_s']['p50']:>6.1f}")
