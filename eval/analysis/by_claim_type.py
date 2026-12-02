"""Correct verdicts per claim family for several verify reports (same split and corpus).

    python eval/analysis/by_claim_type.py dev c3281 hybrid hybrid_newv rerank_bge-base rerank_bge-base_newv
"""
import json, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from eval.analyze import claims_by_id  # noqa: E402

split, tag, *configs = sys.argv[1:]
claims = claims_by_id()
FAMILY = {"future_period": "NEI: fiscal year not yet reported", "past_period": "NEI: year older than the filing",
          "value_true": "value", "value_perturbed": "value", "comparison_increased": "comparison",
          "comparison_decreased": "comparison"}
table = defaultdict(dict); n = defaultdict(int)
for c in configs:
    rows = json.loads((ROOT / f"eval/reports/{c}__verify__{split}__{tag}.json").read_text())["rows"]
    for r in rows:
        cl = claims[r["claim_id"]]
        fam = FAMILY.get(cl.claim_type, f"hand-written ({cl.label})")
        key = (fam, cl.label)
        table[key][c] = table[key].get(c, 0) + (r["predicted"] == cl.label)
        if c == configs[0]:
            n[key] += 1
print(f"{'family / gold label':<52} {'n':>3} " + " ".join(f"{c[:18]:>18}" for c in configs))
for key in sorted(table):
    print(f"{key[0] + ' / ' + key[1]:<52} {n[key]:>3} " + " ".join(f"{table[key].get(c, 0):>18}" for c in configs))
