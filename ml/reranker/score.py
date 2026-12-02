#!/usr/bin/env python3
"""Score every (claim, candidate) pair with off-the-shelf cross-encoder rerankers.

Runs on a rented GPU (AGENTS.md: no transformers on the dev machine). Input is the
candidate union written by eval/analysis/candidate_pool.py --out; output is one
JSONL per model with a relevance score per candidate, read back offline by
eval/analysis/rerank_offline.py.

    python ml/reranker/score.py --smoke     # 2 claims per model, first command of the job
    python ml/reranker/score.py
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POOLS = ROOT / "ml" / "data" / "reranker" / "pools.jsonl"
OUT = ROOT / "ml" / "artifacts" / "reranker"
MODELS = {
    "bge-v2-m3": "BAAI/bge-reranker-v2-m3",
    "bge-base": "BAAI/bge-reranker-base",
    "minilm-l6": "cross-encoder/ms-marco-MiniLM-L-6-v2",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--models", nargs="+", default=list(MODELS))
    parser.add_argument("--max-length", type=int, default=512)
    parser.add_argument("--pools", type=Path, default=POOLS)
    parser.add_argument("--tag", default="", help="suffix for the output files, e.g. _holdout")
    args = parser.parse_args()

    import torch
    from sentence_transformers import CrossEncoder

    rows = [json.loads(line) for line in args.pools.read_text().splitlines()]
    if args.smoke:
        rows = rows[:2]
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"{len(rows)} claims, {sum(len(r['candidates']) for r in rows)} pairs, "
          f"gpu {torch.cuda.get_device_name(0) if torch.cuda.is_available() else '-'}", flush=True)

    for name in args.models:
        model = CrossEncoder(MODELS[name], max_length=args.max_length, device="cuda" if torch.cuda.is_available() else "cpu",
                             model_kwargs={"torch_dtype": torch.float16} if torch.cuda.is_available() else {})
        started = time.time()
        out_path = OUT / (f"smoke_{name}{args.tag}.jsonl" if args.smoke else f"scores_{name}{args.tag}.jsonl")
        with out_path.open("w") as f:
            for r in rows:
                pairs = [(r["claim"], " ".join(c["text"].split())) for c in r["candidates"]]
                scores = model.predict(pairs, batch_size=64, show_progress_bar=False)
                f.write(json.dumps({"claim_id": r["claim_id"],
                                    "scores": {c["chunk_id"]: float(s) for c, s in zip(r["candidates"], scores)}}) + "\n")
        n = sum(len(r["candidates"]) for r in rows)
        print(f"{name}: {n} pairs in {time.time() - started:.1f}s -> {out_path.relative_to(ROOT)}", flush=True)
        del model
        torch.cuda.empty_cache()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
