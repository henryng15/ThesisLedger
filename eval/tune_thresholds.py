#!/usr/bin/env python3
"""Pick the NLI verifier's decision thresholds from a dev-split verify report.

Each row of an nli verify report keeps the best P(entailment) and
P(contradiction) over the retrieved passages. Those do not depend on the
thresholds, so every threshold pair can be scored offline:

    supported      if p_entail >= t_e and p_entail >= p_contradict
    contradicted   elif p_contradict >= t_c
    insufficient   otherwise

    python eval/tune_thresholds.py eval/reports/hybrid__verify__dev__c2289.json \\
        --check eval/reports/hybrid__verify__train__c2289.json

Tune on dev, then score test once with the chosen pair; picking thresholds on
test would report an optimistic number.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.dataset import load_claims, load_human_claims, DATASET_DIR  # noqa: E402
from eval.metrics import classification_scores  # noqa: E402


def predict(p_e: float, p_c: float, t_e: float, t_c: float) -> str:
    if p_e >= t_e and p_e >= p_c:
        return "supported"
    if p_c >= t_c:
        return "contradicted"
    return "insufficient_evidence"


GRID = [round(0.3 + 0.1 * i, 1) for i in range(7)]  # 0.3 .. 0.9: coarse on purpose, dev is one company
DEFAULT = (0.5, 0.5)


def score(rows: list[dict], gold: list[str], t_e: float, t_c: float) -> dict:
    pred = [predict(r["scores"]["p_entail"], r["scores"]["p_contradict"], t_e, t_c) for r in rows]
    s = classification_scores(gold, pred)
    s["committed"] = sum(p != "insufficient_evidence" for p in pred)
    return s


def load(path: Path, labels: dict) -> tuple[list[dict], list[str], dict]:
    report = json.loads(path.read_text())
    rows = [r for r in report["rows"] if r.get("scores")]
    return rows, [labels[r["claim_id"]] for r in rows], report["meta"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path, help="tune on this (dev) verify report")
    parser.add_argument("--check", type=Path, help="score the chosen pair on another non-test report too")
    args = parser.parse_args()

    labels = {c.claim_id: c.label for c in load_claims([DATASET_DIR / "xbrl_claims.jsonl"])}
    labels |= {c.claim_id: c.label for c in load_human_claims()}
    rows, gold, meta = load(args.report, labels)
    if meta["split"] == "test":
        sys.exit("refusing to tune on the test split")

    results = {(t_e, t_c): score(rows, gold, t_e, t_c) for t_e in GRID for t_c in GRID}
    print(f"{len(rows)} {meta['split']} claims. macro-F1 by threshold pair (rows t_entail, cols t_contra):")
    print("        " + " ".join(f"{t_c:>6}" for t_c in GRID))
    for t_e in GRID:
        print(f"  {t_e:>5} " + " ".join(f"{results[(t_e, t_c)]['macro_f1']:>6.3f}" for t_c in GRID))

    # Ties are common on a small dev set; prefer the pair nearest the default
    # rather than an arbitrary one.
    best_f1 = max(s["macro_f1"] for s in results.values())
    tied = [k for k, s in results.items() if s["macro_f1"] >= best_f1 - 1e-9]
    chosen = min(tied, key=lambda k: (abs(k[0] - DEFAULT[0]) + abs(k[1] - DEFAULT[1]), k))
    for name, key in (("default", DEFAULT), ("chosen", chosen)):
        s = results[key]
        per = " ".join(f"{v[:4]} P{m['precision']:.2f}/R{m['recall']:.2f}" for v, m in s["per_class"].items())
        print(f"{name:>8} {key}: macro-F1 {s['macro_f1']:.3f} acc {s['accuracy']:.3f} "
              f"committed {s['committed']}/{len(rows)} | {per}")
    print(f"{len(tied)} pair(s) tie at the best macro-F1; correct claims gained over default: "
          f"{round((results[chosen]['accuracy'] - results[DEFAULT]['accuracy']) * len(rows))}")

    if args.check:
        rows2, gold2, meta2 = load(args.check, labels)
        if meta2["split"] == "test":
            sys.exit("refusing to read the test split")
        for name, key in (("default", DEFAULT), ("chosen", chosen)):
            s = score(rows2, gold2, *key)
            print(f"  check {meta2['split']} {name} {key}: macro-F1 {s['macro_f1']:.3f} acc {s['accuracy']:.3f} "
                  f"committed {s['committed']}/{len(rows2)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
