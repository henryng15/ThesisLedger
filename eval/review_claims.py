#!/usr/bin/env python3
"""Accept, relabel or reject LLM-generated claims, one at a time.

Reads text_claims.candidates.jsonl, shows each claim next to its passage, and
appends the accepted ones to text_claims.jsonl (meta.reviewed = true). Progress
is saved after every answer, so it can be stopped and resumed.

    python eval/review_claims.py              # review everything not yet decided
    python eval/review_claims.py --split test # test split first: it must be 100% reviewed

Keys: [a]ccept · [s]upported / [c]ontradicted / [n]ot addressed (relabel and accept)
      [r]eject · [q]uit
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.dataset import DATASET_DIR, read_jsonl, write_jsonl  # noqa: E402
from eval.build_text_claims import CANDIDATES  # noqa: E402

ACCEPTED = DATASET_DIR / "text_claims.jsonl"
DECISIONS = DATASET_DIR / ".review_decisions.json"
RELABEL = {"s": "supported", "c": "contradicted", "n": "insufficient_evidence"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split")
    args = parser.parse_args()

    candidates = read_jsonl(CANDIDATES)
    decisions: dict[str, str] = json.loads(DECISIONS.read_text()) if DECISIONS.exists() else {}
    todo = [c for c in candidates if c.claim_id not in decisions and (not args.split or c.split == args.split)]
    print(f"{len(todo)} to review ({len(decisions)} decided)\n")

    for i, c in enumerate(todo, 1):
        passage = c.meta.get("source_chunk_text", "")
        for pattern in c.evidence_patterns:
            passage = passage.replace(pattern, f">>> {pattern} <<<")
        print("=" * 78)
        print(f"[{i}/{len(todo)}] {c.claim_id} ({c.split})")
        print(textwrap.fill(passage, 78)[:2500])
        print("-" * 78)
        print(f"CLAIM: {c.text}\nLABEL: {c.label}")
        while True:
            key = input("[a/s/c/n/r/q] > ").strip().lower()
            if key in {"a", "r", "q"} | set(RELABEL):
                break
        if key == "q":
            break
        decisions[c.claim_id] = "reject" if key == "r" else ("accept" if key == "a" else RELABEL[key])
        DECISIONS.write_text(json.dumps(decisions, indent=1))

    accepted = []
    for c in candidates:
        decision = decisions.get(c.claim_id)
        if decision in (None, "reject"):
            continue
        if decision != "accept":
            c.label = decision
            if decision == "insufficient_evidence":
                c.evidence_patterns = []
        c.meta = {k: v for k, v in c.meta.items() if k != "source_chunk_text"} | {"reviewed": True}
        accepted.append(c)
    write_jsonl(ACCEPTED, accepted)
    print(f"\n{len(accepted)} accepted claims in {ACCEPTED.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
