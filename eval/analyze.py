#!/usr/bin/env python3
"""Offline analysis of verify reports: errors, flips between two runs, precision-coverage.

    python eval/analyze.py errors   eval/reports/hybrid__verify__dev__c2289.json
    python eval/analyze.py flips    BASE.json NEW.json
    python eval/analyze.py coverage eval/reports/hybrid__verify__dev__c2289.json

`errors` needs a report written with per-passage scores (the verify stage logs
them). Each error gets the cited passage's filing form, period and whether it
holds the gold evidence; the cause is left for a person to judge.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.dataset import DATASET_DIR, load_claims, load_human_claims  # noqa: E402
from eval.metrics import classification_scores  # noqa: E402


def claims_by_id() -> dict:
    files = [DATASET_DIR / "xbrl_claims.jsonl", DATASET_DIR / "holdout_claims.jsonl"]
    out = {c.claim_id: c for c in load_claims([f for f in files if f.exists()])}
    out |= {c.claim_id: c for c in load_human_claims()}
    return out


def load_rows(path: Path) -> dict[str, dict]:
    return {r["claim_id"]: r for r in json.loads(path.read_text())["rows"] if "error" not in r}


def gold_in_top_k(row: dict) -> bool | None:
    flags = [p.get("is_relevant") for p in row.get("passages", [])]
    if not flags or all(f is None for f in flags):
        return None
    return any(flags)


def errors(path: Path) -> None:
    claims, rows = claims_by_id(), load_rows(path)
    for cid, r in rows.items():
        c = claims[cid]
        if r["predicted"] == c.label:
            continue
        gold = gold_in_top_k(r)
        print(f"=== [{c.label} -> {r['predicted']}] {c.claim_type} ({c.source}) "
              f"gold@k={'unknown' if gold is None else gold}")
        print(f"    {c.text}")
        for i, p in enumerate(r.get("passages", [])):
            mark = "*" if p["chunk_id"] == r.get("chunk_id") else " "
            rel = {True: "gold", False: "-", None: "?"}[p.get("is_relevant")]
            print(f"   {mark}{i} {p['form']} {p['period_end']} e={p['p_entail']:.2f} "
                  f"n={p['p_neutral']:.2f} c={p['p_contradict']:.2f} {rel}")


def binom_two_sided(k: int, n: int) -> float:
    """Exact two-sided sign test on discordant pairs (McNemar exact)."""
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def flips(base_path: Path, new_path: Path) -> None:
    claims, base, new = claims_by_id(), load_rows(base_path), load_rows(new_path)
    common = sorted(set(base) & set(new))
    fixed = [c for c in common if base[c]["predicted"] != claims[c].label and new[c]["predicted"] == claims[c].label]
    broken = [c for c in common if base[c]["predicted"] == claims[c].label and new[c]["predicted"] != claims[c].label]
    changed = [c for c in common if base[c]["predicted"] != new[c]["predicted"]]
    for name, ids in (("fixed (wrong -> right)", fixed), ("broken (right -> wrong)", broken)):
        print(f"{name}: {len(ids)}")
        for c in ids:
            print(f"  {claims[c].label:<22} {base[c]['predicted']:<22} -> {new[c]['predicted']:<22} {claims[c].text}")
    print(f"verdict changed on {len(changed)} of {len(common)} claims; "
          f"exact sign test on fixed vs broken: p = {binom_two_sided(len(fixed), len(fixed) + len(broken)):.3f}")
    for label, rows in (("base", base), ("new", new)):
        s = classification_scores([claims[c].label for c in common], [rows[c]["predicted"] for c in common])
        per = " ".join(f"{v[:4]} P{m['precision']:.2f}/R{m['recall']:.2f}" for v, m in s["per_class"].items())
        n_cov = sum(rows[c]["predicted"] != "insufficient_evidence" for c in common)
        print(f"  {label}: acc {s['accuracy']:.3f} macroF1 {s['macro_f1']:.3f} verdicts {n_cov}/{len(common)} | {per}")


def coverage(path: Path) -> None:
    """Precision of committed verdicts as the confidence bar rises."""
    claims, rows = claims_by_id(), load_rows(path)
    scored = [(max(r["scores"]["p_entail"], r["scores"]["p_contradict"]), r["predicted"] == claims[c].label)
              for c, r in rows.items() if r.get("scores") and r["predicted"] != "insufficient_evidence"]
    print(f"{len(rows)} claims, {len(scored)} committed verdicts at the configured thresholds")
    print(f"  {'min conf':>8} {'committed':>9} {'coverage':>8} {'precision':>9}")
    for bar in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99):
        kept = [ok for conf, ok in scored if conf >= bar]
        if kept:
            print(f"  {bar:>8} {len(kept):>9} {len(kept) / len(rows):>8.2f} {sum(kept) / len(kept):>9.3f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["errors", "flips", "coverage"])
    parser.add_argument("reports", nargs="+", type=Path)
    args = parser.parse_args()
    if args.command == "flips":
        flips(*args.reports[:2])
    else:
        {"errors": errors, "coverage": coverage}[args.command](args.reports[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
