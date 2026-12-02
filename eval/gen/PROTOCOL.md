# Generalization eval protocol (fixed before the pilot)

This file is committed before any filing of the new companies is ingested or any system is
run on them. The pilot may change plumbing (code, commands), not this protocol. Any later
change is logged at the bottom with its date and reason.

## Companies

None of these is in `ml/verifier/train_companies.txt` (verifier 10-K and 10-Q training data)
or in the earlier eval splits (MSFT, NVDA, XOM, AAPL, V, ADBE, LLY).

| split | tickers | note |
|---|---|---|
| `gen_dev` | NKE, HON, NEE | consumer (FY ends May), industrial, utility |
| `gen_holdout` | DIS, TMO, T | media (FY ends Sept/Oct), life-science tools, telecom |

If a company cannot be downloaded or ingested, it is replaced by one from the same sector and
the swap is logged below.

**Corpus:** the latest 10-K plus up to two later 10-Qs per company. It lives in a separate
database, `thesisledger_gen`, reached only through `config.settings_gen`. The shared
`thesisledger` database is not written.

## Claims

There are three groups, always reported separately:

| group | `source` | origin |
|---|---|---|
| template | `xbrl` | `eval/build_xbrl_claims.py`, unchanged templates, about 40 per company |
| AI-written | `ai_written` | written by Claude from the filing text, 24 per company |
| human-written | `human` | the 15 claims in `eval/claims.json`. Old companies, already seen; reference only, never used to choose |

AI-written claims are not human-written, and labels are not human-verified unless a person
signs off on `eval/datasets/gen_review.md`.

### Quota per company (AI-written, 24)

| family | supported | contradicted | insufficient |
|---|---|---|---|
| `annual_value`: a full-year figure | 3 | 3 (2 wrong value, 1 prior-year value attributed to the current year) | |
| `interim_value`: a quarter or year-to-date figure from a 10-Q | 2 | 1 | |
| `comparison`: year over year or quarter over quarter | 3 | 3 (wrong direction or magnitude off by ≥ 5 points) | |
| `mdna_detail`: a segment, driver or other narrative figure | 3 | 1 | |
| `insufficient` | | | 5 |

If a company's filings cannot support a cell, it is filled from the nearest family and the
shortfall is logged.

### Writing rules

- Write the way an investor states a thesis point. Paraphrase; never copy a filing sentence.
- Vary the units (billions, millions, percent, basis points) and the period wording
  ("fiscal 2025", "last year", "the first quarter", "year to date").
- Avoid the template phrasings: `for fiscal year YYYY`,
  `from fiscal year A to fiscal year B`, `<Company> reported <label> of <value>`.
- Numbers in supported claims round correctly to the precision stated.
- Numbers in contradicted claims are off by at least 5% (or the direction is wrong), so no
  label hangs on rounding.
- A contradicted claim must be contradicted by an explicit figure in the corpus. Absence is
  never contradiction.

### Label basis

Every claim records:
- its label
- an exact evidence quote from the filing's cleaned text (supported and contradicted)
- the accession, form and period of that filing
- `evidence_patterns`: distinctive strings from the quote, used as the gold proxy
- `label_status: proposed_machine_checked`.

`eval/gen/check_labels.py` must pass for every claim before any system is run:
- the quote occurs verbatim in the cleaned filing text
- figures match the SEC XBRL company facts where a matching concept exists
- template overlap with the XBRL templates and the 10-Q training hypotheses is reported.

**Insufficient claims are not established by text search.** Each one records in
`meta.nei_basis`:
- the sections that were read (table, note, MD&A passage)
- why no figure in them decides the claim either way.

An unfinished period is not on its own a basis: year-to-date or other reported figures can
already contradict a claim about it. At most one future-period claim per company. A claim
whose basis is uncertain is dropped. Grep results are a secondary signal only.

### Review sheet

`eval/datasets/gen_review.md` holds 20 claims for a person to check, oversampling
insufficient claims. Until someone does, reports say "proposed, machine-checked, not
human-verified".

## Holdout custody

1. The pilot uses NKE only. DIS, TMO and T filings are not downloaded or read until the
   pilot is done.
2. Holdout claims are written to this protocol.
3. Holdout claims are committed, with a sha256 in this file's log, before any end-to-end run
   on `gen_dev`. The file is not edited afterwards.
4. No retrieval, reranker or verifier output is produced on holdout companies until the dev
   choice is committed. Then holdout runs once. Ingesting holdout filings is allowed: it
   produces no model output.

## Metrics

- **Retrieval** (claims with gold patterns):
  - success@1/@5, MRR and cites-gold
  - by group, company and family.
  - A sample of non-gold reranked top-1 passages is read by hand and classified:
    - different metric
    - different period
    - unit
    - on topic but not proving the claim
    - actually valid evidence.
- **Verifier on fixed evidence**, three models (old, 10-Q, same-seed control):
  - Expected labels exist only for supported and contradicted claims paired with their gold
    chunk, checked by hand to be self-sufficient (period header and unit present).
  - Every other passage, including those retrieved for insufficient claims, has no expected
    label and is not assumed neutral. For those, report only the commit rate, then read the
    commits by hand.
- **End-to-end:**
  - macro-F1 with a bootstrap CI, per-class F1 and number of committed verdicts
  - cites-gold
  - paired flips against A, with an exact sign test.
  - All are broken down by group × family × company.
- **Latency** on CPU (4 threads, load average recorded): rerank and end-to-end p50/p95,
  measured, never summed from separate percentiles.

## Configurations

| | retrieval | verifier |
|---|---|---|
| A (baseline) | hybrid RRF (dense[:30] ∪ lexical[:30]) top 5 | old |
| B | hybrid | 10-Q fine-tune |
| C@N | bge-reranker-base over the first N of the RRF list, N ∈ {10, 20, all} | old |
| D@N* | bge-reranker-base at C's best N | 10-Q fine-tune |

## Selection rule (on `gen_dev`, against A)

A candidate qualifies if all four hold:
1. All claims: fixed − broken ≥ 4, and fixed ≥ 2 × broken.
2. AI-written claims alone: fixed > broken.
3. No family loses more than 2 net, and committed verdicts on insufficient claims rise by at
   most 2.
4. Measured CPU end-to-end p95 ≤ 30 s.

If several qualify, take the lowest latency among those within 2 of the best fixed − broken.

**C's best N** is the N with the highest success@5 on dev. A tie goes to the smaller N.

## Holdout rule

- A, B, C@N* and D@N* each run once on holdout, after the dev choice is committed.
- The choice is recommended for integration review only if both hold:
  - holdout fixed > broken with sign-test p < 0.2, and
  - AI-written claims alone: fixed ≥ broken.
- Otherwise the baseline stays.
- If nothing qualifies on dev, holdout still runs once to give baseline generalization
  numbers.

## Change log

- 2026-12-02: protocol fixed, before the pilot.
