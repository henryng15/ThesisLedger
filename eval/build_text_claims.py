#!/usr/bin/env python3
"""Generate candidate narrative claims from filing passages with a local LLM.

XBRL claims cover numbers; this covers prose (business description, risk
factors, MD&A narrative). For each sampled passage the model writes:

- a claim the passage supports, plus the verbatim sentence that supports it
- a contradicted variant of that claim (entity swap, negation, wrong direction)
- a claim on the same topic that the passage does not address

The supporting sentence must appear verbatim in the passage or the candidate is
dropped; it becomes the gold evidence pattern. Labels from a model are not
ground truth, so candidates go to text_claims.candidates.jsonl and only the
ones accepted in eval/review_claims.py reach text_claims.jsonl.

    python eval/build_text_claims.py --per-company 20 --model qwen2.5:7b-instruct \\
        --ollama-url https://<pod>-11434.proxy.runpod.net
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.dataset import DATASET_DIR, EvalClaim, load_splits, normalize, write_jsonl  # noqa: E402

CANDIDATES = DATASET_DIR / "text_claims.candidates.jsonl"
DISPLAY_NAMES = {"AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "V": "Visa", "XOM": "Exxon Mobil"}

PROMPT = """You write test cases for a system that checks claims about {company} against its 10-K.

Passage from {company}'s 10-K:
<<<
{passage}
>>>

Return JSON with exactly these keys:
- "evidence": one sentence copied EXACTLY, character for character, from the passage
- "supported": a short factual claim about {company} that the evidence sentence clearly supports. Paraphrase; do not copy.
- "contradicted": the same claim changed so the evidence sentence clearly refutes it (negate it, swap an entity, or reverse a direction)
- "unaddressed": a plausible claim about {company} on the same topic that the passage neither supports nor refutes

Each claim is one sentence that names {company}. No numbers unless the evidence states them."""


def narrative_chunks(ticker: str) -> list[tuple[str, str]]:
    """Prose-heavy chunks: long enough, and not mostly table digits."""
    from apps.ledger.models import Chunk

    rows = Chunk.objects.filter(filing__company__ticker=ticker).values_list("id", "text")
    keep = []
    for cid, text in rows:
        flat = normalize(text)
        digits = sum(ch.isdigit() for ch in flat)
        sentences = len(re.findall(r"[a-z]\. [A-Z]", flat))
        if len(flat) > 700 and digits / len(flat) < 0.05 and sentences >= 4:
            keep.append((str(cid), flat))
    return keep


def ask(url: str, model: str, prompt: str) -> dict:
    r = requests.post(f"{url}/api/chat", json={
        "model": model, "stream": False, "format": "json",
        "options": {"temperature": 0.3, "seed": 0},
        "messages": [{"role": "user", "content": prompt}],
    }, timeout=600)
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--per-company", type=int, default=20, help="passages sampled per company")
    parser.add_argument("--model", default="qwen2.5:7b-instruct")
    parser.add_argument("--ollama-url", default=os.environ.get("EVAL_OLLAMA_URL", "http://localhost:11434"))
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()

    splits = load_splits()
    rng = random.Random(args.seed)
    out: list[EvalClaim] = []
    for ticker in sorted(t for t in splits if not t.startswith("_")):
        chunks = narrative_chunks(ticker)
        picked = rng.sample(chunks, min(args.per_company, len(chunks)))
        company = DISPLAY_NAMES.get(ticker, ticker)
        kept = 0
        for cid, passage in picked:
            try:
                data = ask(args.ollama_url, args.model, PROMPT.format(company=company, passage=passage))
            except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
                print(f"  {ticker} {cid[:8]}: model error {type(e).__name__}")
                continue
            evidence = normalize(str(data.get("evidence", "")))
            claims = {k: str(data.get(k, "")).strip() for k in ("supported", "contradicted", "unaddressed")}
            if len(evidence) < 30 or evidence not in passage or not all(claims.values()):
                print(f"  {ticker} {cid[:8]}: dropped (evidence not verbatim or a claim missing)")
                continue
            base = f"text-{ticker}-{cid[:8]}"
            meta = {"source_chunk_text": passage, "generator": args.model, "reviewed": False}
            out += [
                EvalClaim(f"{base}-sup", ticker, claims["supported"], "supported", "text", splits[ticker],
                          [evidence], "narrative", dict(meta)),
                EvalClaim(f"{base}-con", ticker, claims["contradicted"], "contradicted", "text", splits[ticker],
                          [evidence], "narrative", dict(meta)),
                EvalClaim(f"{base}-nei", ticker, claims["unaddressed"], "insufficient_evidence", "text",
                          splits[ticker], [], "narrative", dict(meta)),
            ]
            kept += 1
        print(f"{ticker}: {len(chunks)} narrative chunks, {kept}/{len(picked)} passages kept")

    n = write_jsonl(CANDIDATES, out)
    print(f"wrote {n} candidates to {CANDIDATES.relative_to(ROOT)}; review with eval/review_claims.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
