#!/usr/bin/env python3
"""Pick the NLI verifier's decision thresholds from a dev-split verify report.

Each row of an nli verify report keeps the best P(entailment) and
P(contradiction) over the retrieved passages. Those do not depend on the
thresholds, so every threshold pair can be scored offline:

    supported      if p_entail >= t_e and p_entail >= p_contradict
    contradicted   elif p_contradict >= t_c
    insufficient   otherwise

    python eval/tune_thresholds.py eval/reports/nli_finetuned__verify__dev.json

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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()

    report = json.loads(args.report.read_text())
    if report["meta"]["split"] == "test":
        sys.exit("refusing to tune on the test split")
    labels = {c.claim_id: c.label for c in load_claims([DATASET_DIR / "xbrl_claims.jsonl"])}
    labels |= {c.claim_id: c.label for c in load_human_claims()}
    rows = [r for r in report["rows"] if r.get("scores")]
    gold = [labels[r["claim_id"]] for r in rows]

    grid = [round(0.3 + 0.05 * i, 2) for i in range(14)]
    results = []
    for t_e in grid:
        for t_c in grid:
            pred = [predict(r["scores"]["p_entail"], r["scores"]["p_contradict"], t_e, t_c) for r in rows]
            s = classification_scores(gold, pred)
            results.append((s["macro_f1"], s["per_class"]["supported"]["precision"], t_e, t_c, s["accuracy"]))
    results.sort(reverse=True)
    print(f"{len(rows)} dev claims; top threshold pairs by macro-F1:")
    print(f"  {'t_entail':>8} {'t_contra':>8} {'macroF1':>8} {'acc':>6} {'P(sup)':>7}")
    for f1, p_sup, t_e, t_c, acc in results[:8]:
        print(f"  {t_e:>8} {t_c:>8} {f1:>8.3f} {acc:>6.3f} {p_sup:>7.3f}")
    best = results[0]
    print(f"\nchosen: entail_threshold={best[2]} contradict_threshold={best[3]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
