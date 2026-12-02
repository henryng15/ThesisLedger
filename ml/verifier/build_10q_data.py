#!/usr/bin/env python3
"""NLI pairs from 10-Q filings, labelled from the XBRL facts filed in that 10-Q.

The verifier was trained on 10-K passages only, and on dev it reads 10-Q interim
tables as contradicting fiscal-year claims. These pairs teach it what a 10-Q
passage can and cannot establish. No LLM, no "lacks the gold string" negatives:

  interim_value     "X reported revenue of $V for the three months ended DATE"
                    + a chunk holding V            -> entailment
                    the same with V perturbed      -> contradiction
  instant_value     "X had cash of $V as of DATE" for the dates a 10-Q balance
                    sheet carries (quarter end and the prior fiscal year end)
                    -> entailment / contradiction. A 10-Q can hold evidence for
                    a fiscal-year-end claim, and the model must keep using it.
  interim_compare   the same line item, current vs prior-year same-length period,
                    stated in the true and the wrong direction -> entail / contradict
  annual_vs_interim "X reported revenue of $V for fiscal year N" + a chunk that
                    positively holds an interim value of the SAME line item (it
                    contains the pattern of one of this 10-Q's interim facts) and
                    holds neither the annual value in any written form nor any
                    full-year marker -> neutral. N is the last completed fiscal
                    year (true value) or the one in progress (value scaled up,
                    and skipped when a year-to-date figure already reaches it).

Splits follow the verifier's: training companies -> train, its held-out dev
companies (PEP, CAT, ORCL) -> pairdev. With --eval, pairs are also built for the
eval companies (dev XOM, test AAPL/V, holdout) for pair-level comparison only.
They are never written to a training file.

    python ml/verifier/build_10q_data.py            # -> ml/data/verifier_10q/{train,pairdev}.jsonl
    python ml/verifier/build_10q_data.py --eval     # also eval_{dev,test,holdout}.jsonl, 10-Q and 10-K pairs
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from apps.ingestion.chunker import chunk_text  # noqa: E402
from apps.ingestion.cleaner import clean_filing_html  # noqa: E402
from eval.build_xbrl_claims import (  # noqa: E402
    CACHE_DIR, CONCEPTS, DISPLAY_NAMES, FACTS_URL, PERTURBATIONS, facts_in_filing, make_claims,
    phrase_value, sec_get, stable_choice, value_pattern,
)
from eval.dataset import load_splits, normalize  # noqa: E402
from ml.verifier.build_data import DEV_EXTRA, pairs_for_filing, value_forms  # noqa: E402

FILING_DIRS = (ROOT / "data" / "raw", ROOT / "ml" / "data" / "filings")
OUT_DIR = ROOT / "ml" / "data" / "verifier_10q"
LABEL = {"supported": "entailment", "contradicted": "contradiction"}
ANNUAL_MARKERS = re.compile(r"\byears? ended\b|\btwelve months ended\b|\bfull[- ]year\b|\bfiscal (year )?\d{4}\b",
                            re.I)
MONTHS = {3: "three", 6: "six", 9: "nine"}
# Per filing and kind, so no single 10-Q or template dominates.
CAPS = {("interim_value", "entailment"): 10, ("interim_value", "contradiction"): 10,
        ("instant_value", "entailment"): 5, ("instant_value", "contradiction"): 5,
        ("interim_compare", "entailment"): 4, ("interim_compare", "contradiction"): 4,
        ("annual_vs_interim", "neutral"): 14}


def has(chunk: str, pattern: str) -> bool:
    """The figure as a whole number in the text: "19,571" must not match inside "119,571".

    Dollar figures under 1,000 (three digits, no comma) are refused: the manual
    label check found "634" (a tax line, in millions) matching "634 warehouses".
    Per-share figures keep their decimals and stay.
    """
    if "." not in pattern and "," not in pattern:
        return False
    return re.search(rf"(?<![\d,.]){re.escape(pattern)}(?![\d]|[,.]\d)", chunk) is not None


def d(s: str) -> date:
    return date.fromisoformat(s)


def months(start: date, end: date) -> int | None:
    days = (end - start).days
    for m, (lo, hi) in ((3, (80, 100)), (6, (170, 190)), (9, (260, 285))):
        if lo <= days <= hi:
            return m
    return None


def when(end: date) -> str:
    return f"{end.strftime('%B')} {end.day}, {end.year}"


def concept_rows(company_facts: dict, aliases: list[str], unit: str) -> tuple[str, list[dict]] | None:
    gaap = company_facts["facts"].get("us-gaap", {})
    for concept in aliases:
        rows = gaap.get(concept, {}).get("units", {}).get(unit, [])
        if rows:
            return concept, rows
    return None


def pairs_for_10q(ticker: str, company: str, meta: dict, text: str, company_facts: dict, split: str) -> list[dict]:
    chunks = [normalize(c.text) for c in chunk_text(text) if c.text.strip()]
    full = normalize(text)
    accn = meta["accession_number"]
    out: list[dict] = []

    def pair(premise: str, claim: str, label: str, kind: str, cid: str, **extra):
        out.append({"premise": premise, "hypothesis": claim, "label": label, "kind": kind, "form": "10-Q",
                    "ticker": ticker, "split": split, "claim_id": cid, "accession": accn, **extra})

    for label, aliases, kind, unit in CONCEPTS:
        found = concept_rows(company_facts, aliases, unit)
        if not found:
            continue
        concept, rows = found
        mine = [r for r in rows if r.get("accn") == accn and r.get("form") == "10-Q" and r["val"] > 0]
        if not mine:
            continue
        owner = f"{company}'" if company.endswith("s") else f"{company}'s"

        def value_claims(fact_kind: str, facts: list[dict], phrase) -> None:
            for f in facts:
                pat = value_pattern(f["val"], unit)
                gold = [c for c in chunks if has(c, pat)][:2]
                if not gold:
                    continue
                style = stable_choice(f"{accn}{concept}{f['end']}{f.get('start')}", ("billions", "millions"))
                sentence = f"{company} {'had' if fact_kind == 'instant_value' else 'reported'} {label} of {{v}} {phrase(f)}."
                cid = f"q-{ticker}-{concept}-{f.get('start', '')}-{f['end']}"
                for c in gold:
                    pair(c, sentence.format(v=phrase_value(f["val"], unit, style)), "entailment", fact_kind, cid + "-true",
                         evidence=[pat])
                wrong = f["val"] * stable_choice(f"{accn}{concept}{f['end']}factor", PERTURBATIONS)
                wrong_text = phrase_value(wrong, unit, style)
                if value_pattern(wrong, unit) not in full and wrong_text not in full:
                    for c in gold:
                        pair(c, sentence.format(v=wrong_text), "contradiction", fact_kind, cid + "-perturbed",
                             evidence=[pat])

        if kind == "duration":
            interim = [r for r in mine if r.get("start") and months(d(r["start"]), d(r["end"]))]
            value_claims("interim_value", interim,
                         lambda f: f"for the {MONTHS[months(d(f['start']), d(f['end']))]} months ended {when(d(f['end']))}")
            # current vs prior-year period of the same length
            by_len = defaultdict(list)
            for r in interim:
                by_len[months(d(r["start"]), d(r["end"]))].append(r)
            for m, rs in by_len.items():
                rs = sorted(rs, key=lambda r: r["end"])
                for prev, cur in zip(rs, rs[1:]):
                    if not 350 <= (d(cur["end"]) - d(prev["end"])).days <= 380 or prev["val"] == cur["val"]:
                        continue
                    pats = [value_pattern(prev["val"], unit), value_pattern(cur["val"], unit)]
                    gold = [c for c in chunks if all(has(c, p) for p in pats)][:1]
                    for c in gold:
                        up = cur["val"] > prev["val"]
                        for direction in ("increased", "decreased"):
                            truthful = (direction == "increased") == up
                            pair(c, f"{owner} {label} {direction} from the {MONTHS[m]} months ended {when(d(prev['end']))} "
                                    f"to the {MONTHS[m]} months ended {when(d(cur['end']))}.",
                                 "entailment" if truthful else "contradiction", "interim_compare",
                                 f"q-{ticker}-{concept}-{cur['end']}-{m}m-{direction}", evidence=pats)

            # annual claims against chunks that positively hold this line item's interim values
            annual = {}
            for r in rows:
                if r.get("form") == "10-K" and r.get("start") and 330 <= (d(r["end"]) - d(r["start"])).days <= 380:
                    annual[r["end"]] = r["val"]  # later filings overwrite: restated values win
            period_end = d(meta["period_end"])
            completed = sorted(e for e in annual if d(e) < period_end)
            if not completed:
                continue
            last_end = completed[-1]
            ytd = [r for r in interim if d(r["start"]) > d(last_end)]
            ytd_max = max((r["val"] for r in ytd), default=0)
            claims = [(f"for fiscal year {d(last_end).year}", annual[last_end], [annual[last_end]], "completed")]
            future = annual[last_end] * stable_choice(f"{accn}{concept}future", (1.08, 1.12, 1.15))
            if future > ytd_max:
                claims.append((f"for fiscal year {d(last_end).year + 1}", future, [future, annual[last_end]], "in_progress"))
            interim_pats = {value_pattern(r["val"], unit) for r in interim}
            for phrase, value, avoid, which in claims:
                forbidden = [f for v in avoid for f in value_forms(v, unit)]
                ok = [c for c in chunks if any(has(c, p) for p in interim_pats)
                      and not any(f in c for f in forbidden) and not ANNUAL_MARKERS.search(c)]
                if ok:
                    c = ok[stable_choice(f"{accn}{concept}{which}", list(range(len(ok))))]
                    pair(c, f"{company} reported {label} of {phrase_value(value, unit, 'billions')} {phrase}.", "neutral",
                         "annual_vs_interim", f"q-{ticker}-{concept}-{which}", year_kind=which,
                         evidence=sorted(p for p in interim_pats if has(c, p)))
        else:
            value_claims("instant_value", mine, lambda f: f"as of {when(d(f['end']))}")

    # cap per (kind, label) so one filing or template cannot dominate
    rng = random.Random(accn)
    capped = []
    groups = defaultdict(list)
    for p in out:
        groups[(p["kind"], p["label"])].append(p)
    for key, ps in groups.items():
        rng.shuffle(ps)
        capped.extend(ps[:CAPS.get(key, 0)])
    return capped


def filings(form: str):
    for base in FILING_DIRS:
        for meta_path in sorted(base.glob("*/*.meta.json")):
            meta = json.loads(meta_path.read_text())
            if meta.get("form", "10-K") != form:
                continue
            html = meta_path.with_name(meta_path.name.replace(".meta.json", ".htm"))
            yield meta, clean_filing_html(html.read_text(encoding="utf-8", errors="replace"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--eval", action="store_true", help="also build pair sets for the eval companies")
    parser.add_argument("--holdout", nargs="*", default=["ADBE", "LLY"])
    args = parser.parse_args()

    splits = load_splits()
    holdout = set(args.holdout)
    ua = next((line.split("=", 1)[1].strip().strip('"') for line in (ROOT / ".env").read_text().splitlines()
               if line.startswith("SEC_USER_AGENT=")), "")

    def role(ticker: str) -> str:
        if ticker in holdout:
            return "eval_holdout"
        s = splits.get(ticker)
        if s == "dev":
            return "eval_dev"
        if s == "test":
            return "eval_test"
        return "pairdev" if ticker in DEV_EXTRA else "train"

    rows: list[dict] = []
    for meta, text in filings("10-Q"):
        ticker = meta["ticker"]
        r = role(ticker)
        if r.startswith("eval") and not args.eval:
            continue
        facts = sec_get(FACTS_URL.format(cik=meta["cik"].zfill(10)), CACHE_DIR / f"{meta['cik'].zfill(10)}.json", ua)
        company = DISPLAY_NAMES.get(ticker, facts.get("entityName", ticker))
        ps = pairs_for_10q(ticker, company, meta, text, facts, r)
        print(f"{ticker:<5} {r:<12} 10-Q {meta['period_end']} {len(ps):>3} pairs "
              f"{dict(Counter((p['kind'], p['label']) for p in ps))}", flush=True)
        rows.extend(ps)

    if args.eval:  # 10-K pairs for the eval companies, built as the training data was
        for meta, text in filings("10-K"):
            ticker = meta["ticker"]
            r = role(ticker)
            if not r.startswith("eval"):
                continue
            facts = sec_get(FACTS_URL.format(cik=meta["cik"].zfill(10)), CACHE_DIR / f"{meta['cik'].zfill(10)}.json", ua)
            company = DISPLAY_NAMES.get(ticker, facts.get("entityName", ticker))
            claims = make_claims(ticker, company, facts_in_filing(facts, meta["accession_number"]), text, r)
            ps = [{**p, "form": "10-K"} for p in pairs_for_filing(ticker, text, claims, r)]
            print(f"{ticker:<5} {r:<12} 10-K {meta['period_end']} {len(ps):>3} pairs", flush=True)
            rows.extend(ps)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    stats = {}
    for name in sorted({r["split"] for r in rows}):
        part = [r for r in rows if r["split"] == name]
        (args.out_dir / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in part))
        stats[name] = {"pairs": len(part), "by_form_kind_label": {f"{k[0]}|{k[1]}|{k[2]}": n for k, n in
                       sorted(Counter((r["form"], r["kind"], r["label"]) for r in part).items())},
                       "tickers": sorted({r["ticker"] for r in part})}
    (args.out_dir / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps({k: {"pairs": v["pairs"], "tickers": v["tickers"]} for k, v in stats.items()}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
