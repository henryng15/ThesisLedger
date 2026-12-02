#!/usr/bin/env python3
"""Generate labelled claims from SEC XBRL facts, with no LLM involved.

Every number a 10-K reports is also filed as structured XBRL. Turning those
facts into sentences gives claims whose verdict is known exactly:

- supported:      the reported value, phrased in billions or exact millions
- contradicted:   the value perturbed by 20-30%, or a comparison stated in the
                  wrong direction
- insufficient:   a result for a fiscal year the filing cannot report yet

Only facts filed in the ingested 10-K itself (matched by accession number) are
used, and only when the value appears verbatim in that filing's text, so gold
evidence is guaranteed to exist in the corpus.

Usage:
    python eval/build_xbrl_claims.py                    # writes eval/datasets/xbrl_claims.jsonl
    python eval/build_xbrl_claims.py --per-company 45 --seed 7
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from apps.ingestion.cleaner import clean_filing_html  # noqa: E402
from eval.dataset import DATASET_DIR, EvalClaim, load_splits, normalize, write_jsonl  # noqa: E402

RAW_DIR = ROOT / "data" / "raw"
CACHE_DIR = ROOT / "eval" / ".sec_cache"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

# label, us-gaap concept aliases (first one present wins), kind, unit
CONCEPTS = [
    ("total revenue", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                       "RevenueFromContractWithCustomerIncludingAssessedTax"], "duration", "USD"),
    ("net income", ["NetIncomeLoss"], "duration", "USD"),
    ("gross profit", ["GrossProfit"], "duration", "USD"),
    ("operating income", ["OperatingIncomeLoss"], "duration", "USD"),
    ("research and development expense", ["ResearchAndDevelopmentExpense"], "duration", "USD"),
    ("cost of revenue", ["CostOfRevenue", "CostOfGoodsAndServicesSold"], "duration", "USD"),
    ("income tax expense", ["IncomeTaxExpenseBenefit"], "duration", "USD"),
    ("net cash provided by operating activities",
     ["NetCashProvidedByUsedInOperatingActivities"], "duration", "USD"),
    ("capital expenditures", ["PaymentsToAcquirePropertyPlantAndEquipment"], "duration", "USD"),
    ("diluted earnings per share", ["EarningsPerShareDiluted"], "duration", "USD/shares"),
    ("cash and cash equivalents", ["CashAndCashEquivalentsAtCarryingValue"], "instant", "USD"),
    ("total assets", ["Assets"], "instant", "USD"),
    ("total liabilities", ["Liabilities"], "instant", "USD"),
    ("total stockholders' equity", ["StockholdersEquity"], "instant", "USD"),
    ("long-term debt", ["LongTermDebtNoncurrent", "LongTermDebt"], "instant", "USD"),
]

PERTURBATIONS = (0.7, 0.75, 1.25, 1.3)

# How claims name the company; XBRL entity names are legal names ("NVIDIA CORP").
DISPLAY_NAMES = {
    "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "V": "Visa", "XOM": "Exxon Mobil",
    # verifier training companies (ml/verifier/train_companies.txt)
    "JPM": "JPMorgan Chase", "BAC": "Bank of America", "JNJ": "Johnson & Johnson",
    "PFE": "Pfizer", "UNH": "UnitedHealth", "PG": "Procter & Gamble", "KO": "Coca-Cola",
    "PEP": "PepsiCo", "WMT": "Walmart", "COST": "Costco", "HD": "Home Depot",
    "MCD": "McDonald's", "CVX": "Chevron", "COP": "ConocoPhillips", "CAT": "Caterpillar",
    "BA": "Boeing", "CSCO": "Cisco", "ORCL": "Oracle", "INTC": "Intel", "NFLX": "Netflix",
    # holdout eval companies, used nowhere else (eval/datasets/holdout_claims.jsonl)
    "ADBE": "Adobe", "LLY": "Eli Lilly",
}


@dataclass
class Fact:
    label: str
    concept: str
    kind: str
    unit: str
    value: float
    end: date
    start: date | None

    @property
    def fiscal_year(self) -> int:
        return self.end.year

    @property
    def period_phrase(self) -> str:
        if self.kind == "instant":
            return f"as of {self.end.strftime('%B')} {self.end.day}, {self.end.year}"
        return f"for fiscal year {self.fiscal_year}"

    def pattern(self) -> str:
        """How the value appears in the filing's tables."""
        return value_pattern(self.value, self.unit)


def value_pattern(value: float, unit: str) -> str:
    if unit == "USD/shares":
        return f"{value:.2f}"
    return f"{value / 1e6:,.0f}"


def phrase_value(value: float, unit: str, style: str) -> str:
    if unit == "USD/shares":
        return f"${value:.2f}"
    if style == "billions" and abs(value) >= 1e9:
        return f"${value / 1e9:,.1f} billion"
    return f"${value / 1e6:,.0f} million"


def stable_choice(key: str, options):
    """Deterministic per-key choice, independent of iteration order."""
    digest = int(hashlib.sha256(key.encode()).hexdigest(), 16)
    return options[digest % len(options)]


def sec_get(url: str, cache: Path, user_agent: str) -> dict:
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    response = requests.get(url, headers={"User-Agent": user_agent}, timeout=60)
    response.raise_for_status()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(response.text, encoding="utf-8")
    time.sleep(0.2)  # stay well under SEC's 10 requests/second
    return response.json()


def parse_date(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def facts_in_filing(company_facts: dict, accession: str) -> list[Fact]:
    """Facts reported in this specific 10-K, one per (concept label, period)."""
    gaap = company_facts["facts"].get("us-gaap", {})
    out: dict[tuple, Fact] = {}
    for label, aliases, kind, unit in CONCEPTS:
        for concept in aliases:
            values = gaap.get(concept, {}).get("units", {}).get(unit, [])
            rows = [v for v in values if v.get("accn") == accession and v.get("form") == "10-K"]
            if not rows:
                continue
            for v in rows:
                start, end = parse_date(v.get("start")), parse_date(v["end"])
                if kind == "duration":
                    if start is None or not 330 <= (end - start).days <= 380:
                        continue  # quarterly or odd-length periods
                if v["val"] <= 0:
                    continue
                out.setdefault((label, end), Fact(label, concept, kind, unit, float(v["val"]), end, start))
            break  # first alias with data wins
    return sorted(out.values(), key=lambda f: (f.label, f.end))


def make_claims(ticker: str, company: str, facts: list[Fact], filing_text: str, split: str) -> list[EvalClaim]:
    text = normalize(filing_text)
    present = [f for f in facts if f.pattern() in text]
    claims: list[EvalClaim] = []

    def add(kind: str, label: str, sentence: str, patterns: list[str], fact: Fact, **meta):
        claims.append(EvalClaim(
            claim_id=f"xbrl-{ticker}-{fact.concept}-{fact.end.isoformat()}-{kind}",
            ticker=ticker, text=sentence, label=label, source="xbrl", split=split,
            evidence_patterns=patterns, claim_type=kind,
            meta={"concept": fact.concept, "period_end": fact.end.isoformat(), "value": fact.value, **meta},
        ))

    for f in present:
        style = stable_choice(f"{ticker}{f.concept}{f.end}", ("billions", "millions"))
        verb = "had" if f.kind == "instant" else "reported"
        sentence = f"{company} {verb} {f.label} of {{v}} {f.period_phrase}."

        add("value_true", "supported", sentence.format(v=phrase_value(f.value, f.unit, style)),
            [f.pattern()], f, style=style)

        factor = stable_choice(f"{ticker}{f.concept}{f.end}factor", PERTURBATIONS)
        wrong = f.value * factor
        wrong_text = phrase_value(wrong, f.unit, style)
        if value_pattern(wrong, f.unit) not in text and wrong_text not in text:
            add("value_perturbed", "contradicted", sentence.format(v=wrong_text),
                [f.pattern()], f, style=style, factor=factor)

    # Comparisons between consecutive periods of the same concept.
    by_label: dict[str, list[Fact]] = {}
    for f in present:
        by_label.setdefault(f.label, []).append(f)
    for label, series in by_label.items():
        for prev, cur in zip(series, series[1:]):
            if prev.value == cur.value:
                continue
            went_up = cur.value > prev.value
            if cur.kind == "instant":
                when = f"from {prev.period_phrase[6:]} to {cur.period_phrase[6:]}"
            else:
                when = f"from fiscal year {prev.fiscal_year} to fiscal year {cur.fiscal_year}"
            for direction in ("increased", "decreased"):
                truthful = (direction == "increased") == went_up
                owner = f"{company}'" if company.endswith("s") else f"{company}'s"
                add(f"comparison_{direction}", "supported" if truthful else "contradicted",
                    f"{owner} {label} {direction} {when}.",
                    [prev.pattern(), cur.pattern()], cur, previous_value=prev.value)

    # Periods the filing cannot address: a fiscal year after its latest one, or
    # one older than the three years of results a 10-K presents.
    durations = [f for f in present if f.kind == "duration"]
    latest = max((f.end for f in durations), default=None)
    earliest_year = min((f.fiscal_year for f in durations), default=None)
    for f in durations:
        if f.end == latest:
            future = f.value * stable_choice(f"{ticker}{f.concept}future", (1.08, 1.12, 1.15))
            add("future_period", "insufficient_evidence",
                f"{company} reported {f.label} of {phrase_value(future, f.unit, 'billions')} "
                f"for fiscal year {f.fiscal_year + 1}.",
                [], f)
        if f.fiscal_year == earliest_year:
            past = f.value * stable_choice(f"{ticker}{f.concept}past", (0.8, 0.85, 0.9))
            add("past_period", "insufficient_evidence",
                f"{company} reported {f.label} of {phrase_value(past, f.unit, 'billions')} "
                f"for fiscal year {f.fiscal_year - 2}.",
                [], f)
    return claims


def template_family(claim: EvalClaim) -> str:
    """Group claim types for balancing: value, comparison, future, past."""
    return claim.claim_type.split("_")[0]


def balanced_sample(claims: list[EvalClaim], per_company: int, seed: int) -> list[EvalClaim]:
    """Equal thirds per verdict where possible, preferring varied claim types."""
    rng = random.Random(seed)
    by_label: dict[str, list[EvalClaim]] = {}
    for c in claims:
        by_label.setdefault(c.label, []).append(c)
    quota = per_company // 3
    picked: list[EvalClaim] = []
    for label in ("supported", "contradicted", "insufficient_evidence"):
        group = sorted(by_label.get(label, []), key=lambda c: c.claim_id)
        rng.shuffle(group)
        # round-robin over template families so one template does not dominate
        by_type: dict[str, list[EvalClaim]] = {}
        for c in group:
            by_type.setdefault(template_family(c), []).append(c)
        chosen: list[EvalClaim] = []
        while len(chosen) < quota and any(by_type.values()):
            for t in sorted(by_type):
                if by_type[t] and len(chosen) < quota:
                    chosen.append(by_type[t].pop())
        picked.extend(chosen)
    return sorted(picked, key=lambda c: c.claim_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=DATASET_DIR / "xbrl_claims.jsonl")
    parser.add_argument("--per-company", type=int, default=45)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--user-agent", default=os.getenv("SEC_USER_AGENT", ""))
    args = parser.parse_args()

    user_agent = args.user_agent
    if not user_agent:
        env_file = ROOT / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if line.startswith("SEC_USER_AGENT="):
                    user_agent = line.split("=", 1)[1].strip().strip('"')
    if not user_agent:
        sys.exit("error: set SEC_USER_AGENT (SEC rejects requests without a contact)")

    splits = load_splits()
    all_claims: list[EvalClaim] = []
    for meta_path in sorted(RAW_DIR.glob("*/*.meta.json")):
        meta = json.loads(meta_path.read_text())
        ticker = meta["ticker"]
        if ticker not in splits:
            print(f"skip {ticker}: not in splits.json")
            continue
        html_path = meta_path.with_name(meta_path.name.replace(".meta.json", ".htm"))
        filing_text = clean_filing_html(html_path.read_text(encoding="utf-8", errors="replace"))
        cik = meta["cik"].zfill(10)
        company_facts = sec_get(FACTS_URL.format(cik=cik), CACHE_DIR / f"{cik}.json", user_agent)
        company = DISPLAY_NAMES.get(ticker, company_facts.get("entityName", ticker))

        facts = facts_in_filing(company_facts, meta["accession_number"])
        candidates = make_claims(ticker, company, facts, filing_text, splits[ticker])
        chosen = balanced_sample(candidates, args.per_company, args.seed)
        counts = {v: sum(c.label == v for c in chosen) for v in ("supported", "contradicted", "insufficient_evidence")}
        print(f"{ticker}: {len(facts)} facts, {len(candidates)} candidate claims, kept {len(chosen)} {counts}")
        all_claims.extend(chosen)

    n = write_jsonl(args.out, all_claims)
    print(f"wrote {n} claims to {args.out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
