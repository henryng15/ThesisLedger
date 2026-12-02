#!/usr/bin/env python3
"""Check whether insufficient_evidence labels still hold once 10-Qs are in the corpus.

The XBRL claims were labelled against one 10-K. A `future_period` claim ("X
reported revenue of $V for fiscal year N+1") stays unverifiable while year N+1
is unfinished - unless a 10-Q in the corpus already reports a year-to-date value
that rules it out. Whether a YTD figure can rule it out depends on the line item:

  additive, never negative   revenue, cost of revenue, R&D, capex:
                             YTD > claimed full year  =>  the claim is false,
                             so the label should be `contradicted`
  additive, can go negative  net income, operating income, gross profit, tax,
                             operating cash flow: a later quarter can pull the
                             total down, so YTD > claim proves nothing; flagged
                             for a person to look at, never relabelled
  not additive               diluted EPS (share counts change): skipped

`past_period` claims name a year older than the 10-K presents; the check is
whether any filing in the corpus reports that year for the line item at all.

Uses the cached SEC companyfacts in eval/.sec_cache and the accession numbers in
data/raw/*/*.meta.json - only facts filed in a corpus filing count.

    python eval/audit_labels.py                       # eval/datasets/xbrl_claims.jsonl
    python eval/audit_labels.py holdout_claims.jsonl
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.dataset import DATASET_DIR, load_claims  # noqa: E402

RAW_DIR = ROOT / "data" / "raw"
CACHE_DIR = ROOT / "eval" / ".sec_cache"

ADDITIVE_NONNEGATIVE = {
    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax", "CostOfRevenue",
    "CostOfGoodsAndServicesSold", "ResearchAndDevelopmentExpense",
    "PaymentsToAcquirePropertyPlantAndEquipment",
}
ADDITIVE_SIGNED = {
    "NetIncomeLoss", "OperatingIncomeLoss", "GrossProfit", "IncomeTaxExpenseBenefit",
    "NetCashProvidedByUsedInOperatingActivities",
}
NOT_ADDITIVE = {"EarningsPerShareDiluted"}
CLAIMED_VALUE = re.compile(r"of \$([\d,.]+) (billion|million)")


def claimed_value(text: str) -> float | None:
    m = CLAIMED_VALUE.search(text)
    if not m:
        return None
    return float(m.group(1).replace(",", "")) * (1e9 if m.group(2) == "billion" else 1e6)


def corpus_filings() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for meta_path in sorted(RAW_DIR.glob("*/*.meta.json")):
        meta = json.loads(meta_path.read_text())
        out[meta["ticker"]].append(meta)  # 10-K sidecars predate the "form" key
    return out


def facts_for(meta: dict, concept: str) -> list[dict]:
    path = CACHE_DIR / f"{meta['cik'].zfill(10)}.json"
    if not path.exists():
        return []
    facts = json.loads(path.read_text())["facts"].get("us-gaap", {}).get(concept, {}).get("units", {})
    return [v for unit in facts.values() for v in unit]


def main() -> int:
    files = sys.argv[1:] or ["xbrl_claims.jsonl"]
    claims = [c for c in load_claims([DATASET_DIR / f for f in files])
              if c.claim_type in ("future_period", "past_period")]
    filings = corpus_filings()
    counts: dict[str, int] = defaultdict(int)

    for c in sorted(claims, key=lambda c: (c.split, c.claim_id)):
        concept, year_end = c.meta["concept"], c.meta["period_end"]
        corpus = filings.get(c.ticker, [])
        accessions = {m["accession_number"]: m for m in corpus}
        rows = [v for m in corpus for v in facts_for(m, concept) if v.get("accn") in accessions]

        if c.claim_type == "past_period":
            target_year = int(re.search(r"fiscal year (\d{4})", c.text).group(1))
            hits = [v for v in rows if v.get("fy") == target_year or v["end"].startswith(str(target_year))]
            verdict = "REVIEW: year reported in corpus" if hits else "holds"
            counts[f"past_period {verdict}"] += 1
            if hits:
                print(f"[{c.split}] {c.claim_id}: {verdict} ({len(hits)} facts)")
            continue

        claim_v = claimed_value(c.text)
        # YTD facts from the corpus 10-Qs that start where the claimed fiscal year starts.
        prior_end = year_end
        ytd = [v for v in rows if accessions[v["accn"]].get("form", "10-K") == "10-Q" and v.get("start")
               and v["start"] > prior_end and v["end"] > prior_end]
        # The year-to-date figure: latest end date, and of those the earliest start.
        longest = min(ytd, key=lambda v: (-int(v["end"].replace("-", "")), v["start"]), default=None)

        if concept in NOT_ADDITIVE:
            verdict = "skipped (not additive)"
        elif longest is None or claim_v is None:
            verdict = "unknown (no YTD fact in corpus 10-Qs)"
        elif longest["val"] <= claim_v:
            verdict = "holds (YTD below claim)"
        elif concept in ADDITIVE_NONNEGATIVE:
            verdict = "WRONG: YTD exceeds claimed full year -> contradicted"
        else:
            verdict = "REVIEW: YTD exceeds claim, but item can go negative"
        counts[f"future_period {verdict}"] += 1
        ytd_txt = (f"YTD {longest['start']}..{longest['end']} = {longest['val'] / 1e9:.2f}B"
                   if longest else "no YTD")
        claim_txt = f"{claim_v / 1e9:.2f}B" if claim_v else "?"
        print(f"[{c.split}] {c.ticker} {concept}: claim {claim_txt}, {ytd_txt} -> {verdict}")

    print("\nsummary:")
    for key, n in sorted(counts.items()):
        print(f"  {n:>3}  {key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
