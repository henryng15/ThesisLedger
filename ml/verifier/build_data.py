#!/usr/bin/env python3
"""Build NLI training pairs for the claim verifier from SEC 10-K filings.

For each filing of a train or dev company, the text is chunked exactly as the
app chunks it, every XBRL claim candidate is generated
(eval/build_xbrl_claims.make_claims), and each claim is paired with passages:

  supported / contradicted claim + a chunk holding its gold evidence
      -> entailment / contradiction
  the same claim + the highest-BM25 chunk holding none of its values
      -> neutral (a hard negative: on topic, but silent on the claim)
  insufficient-evidence claim + the chunk holding that line item's reported
  value, and + its top BM25 chunk
      -> neutral (same line item, a year the filing does not cover)

Companies in the eval test split are refused, so the verifier never trains on
a filing it is scored on.

    python ml/verifier/build_data.py            # -> ml/data/verifier/{train,dev}.jsonl
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from apps.ingestion.chunker import chunk_text  # noqa: E402
from apps.ingestion.cleaner import clean_filing_html  # noqa: E402
from eval.build_xbrl_claims import (  # noqa: E402
    CACHE_DIR,
    DISPLAY_NAMES,
    FACTS_URL,
    facts_in_filing,
    make_claims,
    phrase_value,
    sec_get,
    value_pattern,
)
from eval.dataset import is_relevant, load_splits, normalize  # noqa: E402

FILING_DIRS = (ROOT / "data" / "raw", ROOT / "ml" / "data" / "filings")
OUT_DIR = ROOT / "ml" / "data" / "verifier"
# Held out from training to give threshold tuning and early stopping more than
# one company's worth of dev data.
DEV_EXTRA = {"PEP", "CAT", "ORCL"}
LABEL = {"supported": "entailment", "contradicted": "contradiction", "insufficient_evidence": "neutral"}
TOKEN = re.compile(r"[a-z0-9]+")


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.tokens = [TOKEN.findall(d.lower()) for d in docs]
        self.k1, self.b = k1, b
        self.avg = sum(map(len, self.tokens)) / max(1, len(self.tokens))
        df = Counter(t for toks in self.tokens for t in set(toks))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(toks) for toks in self.tokens]

    def rank(self, query: str) -> list[int]:
        q = TOKEN.findall(query.lower())
        scores = []
        for i, tf in enumerate(self.tf):
            norm = self.k1 * (1 - self.b + self.b * len(self.tokens[i]) / self.avg)
            scores.append(sum(self.idf.get(t, 0) * tf[t] * (self.k1 + 1) / (tf[t] + norm) for t in q if t in tf))
        return sorted(range(len(scores)), key=lambda i: -scores[i])


def value_forms(value: float, unit: str) -> list[str]:
    """Every way the builder might write a value, so 'silent' chunks really are."""
    return [value_pattern(value, unit), phrase_value(value, unit, "billions").lstrip("$"),
            phrase_value(value, unit, "millions").lstrip("$")]


def pairs_for_filing(ticker: str, filing_text: str, claims, split: str) -> list[dict]:
    chunks = [normalize(c.text) for c in chunk_text(filing_text) if c.text.strip()]
    bm25 = BM25(chunks)
    out = []

    def pair(premise: str, claim, label: str, kind: str):
        out.append({"premise": premise, "hypothesis": claim.text, "label": label, "kind": kind,
                    "ticker": ticker, "split": split, "claim_type": claim.claim_type,
                    "claim_id": claim.claim_id})

    for claim in claims:
        meta = claim.meta
        unit = "USD/shares" if "PerShare" in meta["concept"] else "USD"
        values = [meta["value"]] + ([meta["previous_value"]] if "previous_value" in meta else [])
        forms = [f for v in values for f in value_forms(v, unit)]

        def silent(chunk: str) -> bool:
            return not any(f in chunk for f in forms)

        if claim.label != "insufficient_evidence":
            gold = [c for c in chunks if is_relevant(c, claim.evidence_patterns)][:2]
            for chunk in gold:
                pair(chunk, claim, LABEL[claim.label], "gold")
            if not gold:
                continue
        else:
            same_item = [c for c in chunks if value_pattern(meta["value"], unit) in c][:1]
            for chunk in same_item:
                pair(chunk, claim, "neutral", "same_line_item")

        negative = next((chunks[i] for i in bm25.rank(claim.text) if silent(chunks[i])), None)
        if negative:
            pair(negative, claim, "neutral", "bm25_negative")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    splits = load_splits()
    test_tickers = {t for t, s in splits.items() if s in ("test", "holdout")}
    dev_tickers = {t for t, s in splits.items() if s == "dev"} | DEV_EXTRA
    user_agent = next((line.split("=", 1)[1].strip().strip('"') for line in (ROOT / ".env").read_text().splitlines()
                       if line.startswith("SEC_USER_AGENT=")), "")

    rows: list[dict] = []
    for base in FILING_DIRS:
        for meta_path in sorted(base.glob("*/*.meta.json")):
            meta = json.loads(meta_path.read_text())
            ticker = meta["ticker"]
            if ticker in test_tickers:
                print(f"skip {ticker}: eval test company")
                continue
            split = "dev" if ticker in dev_tickers else "train"
            html = meta_path.with_name(meta_path.name.replace(".meta.json", ".htm")).read_text(
                encoding="utf-8", errors="replace")
            text = clean_filing_html(html)
            cik = meta["cik"].zfill(10)
            facts_json = sec_get(FACTS_URL.format(cik=cik), CACHE_DIR / f"{cik}.json", user_agent)
            facts = facts_in_filing(facts_json, meta["accession_number"])
            company = DISPLAY_NAMES.get(ticker, facts_json.get("entityName", ticker))
            claims = make_claims(ticker, company, facts, text, split)
            pairs = pairs_for_filing(ticker, text, claims, split)
            labels = Counter(p["label"] for p in pairs)
            print(f"{ticker:<5} {split:<5} {len(facts):>3} facts {len(claims):>4} claims "
                  f"{len(pairs):>4} pairs {dict(labels)}", flush=True)
            rows.extend(pairs)

    seen, unique = set(), []
    for r in rows:
        key = (r["premise"], r["hypothesis"])
        if key not in seen:
            seen.add(key)
            unique.append(r)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    stats = {}
    for split in ("train", "dev"):
        part = [r for r in unique if r["split"] == split]
        (args.out_dir / f"{split}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in part))
        stats[split] = {"pairs": len(part), "labels": dict(Counter(r["label"] for r in part)),
                        "tickers": sorted({r["ticker"] for r in part})}
    (args.out_dir / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
