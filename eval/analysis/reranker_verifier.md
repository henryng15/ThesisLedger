# Reranker + 10-Q verifier · plan and selection rule (written before results)

Branch `exp/reranker-verifier`, from `exp/reranker`. This section was committed
before the retrained verifier existed and before any B/D configuration was run.

## Question

Does a verifier that has seen 10-Q passages improve the pipeline, alone (B) or
behind a reranker (D), over the shipping baseline (A), and over reranking alone (C)?

| | retrieval | verifier |
|---|---|---|
| A | hybrid_rrf, top 5 | original fine-tuned (`ml/artifacts/verifier/finetuned`) |
| B | hybrid_rrf, top 5 | retrained with 10-Q pairs (`ml/artifacts/verifier_new/finetuned`) |
| C | hybrid pool-30 union reranked, top 5 | original |
| D | same as C | retrained with 10-Q pairs |

C and D are run with both bge-reranker-v2-m3 and bge-reranker-base.

## Data roles

- **dev** (XOM, 44 claims): selection.
- **train** (MSFT, NVDA, 90): secondary check only. Both verifiers trained on these
  companies' 10-K pairs, and the new one also on their 10-Q pairs.
- **test** (AAPL, V, 15 hand-written): already read, exploratory.
- **holdout** (ADBE, LLY, 86 claims): added for this round, used for no training data
  and no selection, run once after the configuration is fixed. One ambiguous label
  was removed before any run (Eli Lilly operating cash flow for fiscal year 2026: the
  nine-month YTD of 27.4B already exceeds the claimed 19.3B, but the item can go
  negative in a quarter, so the label is neither safely NEI nor safely contradicted).
  Before this was written, the only holdout numbers seen were retrieval statistics of
  the hybrid candidate pool.

## Selection rule

1. **Verifier, pair level.** The new verifier must not lose old ability: on 10-K
   pairs of companies it never trained on (`ml/data/verifier/dev.jsonl`, PEP, CAT,
   ORCL, XOM), its macro-F1 may not fall more than 0.02 below the control. The
   control is the same recipe and seed without 10-Q pairs. If it falls further, B and
   D are reported but not chosen.
2. **Pipeline, dev.** A configuration replaces A only if, on dev, paired flips
   against A give fixed − broken ≥ 4 and fixed ≥ 2x broken. When several pass, take
   the highest dev macro-F1. A tie within one claim goes to the cheaper configuration
   (no reranker < bge-base < bge-v2-m3).
3. **Holdout**, once, for the chosen configuration and A. It is reported, not used
   to choose. If nothing passes rule 2, the holdout still runs A, B, C and D, as a
   description.
4. **Integration** only if the chosen configuration also holds up on holdout
   (fixed ≥ broken) and its measured CPU latency per claim is acceptable for an
   asynchronous job (p95 under 30 s).

## Amendment after an independent review (still before any B/D result)

A read-only review of the data and design (a separate agent, while the GPU job was
running) found the following. These amendments replace the rule above where they
conflict.

- **The bar had been loosened.** Rule 2's "fixed ≥ 2x broken" was written after C
  scored 6/4 and 5/3 against the earlier "fixed ≥ 3x broken". With three new
  candidates (B and two Ds), the looser bar passes a no-effect configuration often:
  an exact null pass rate of 0.11-0.17 per candidate. **Rule 2 is now: fixed − broken
  ≥ 4 and fixed ≥ 3x broken.** Every comparison also reports the exact two-sided sign
  test p on the discordant flips. "A tie within one claim" means accuracy within one
  claim (1/44).
- **The holdout gate in rule 4 is weak** (fixed ≥ broken passes about half of no-effect
  cases). It stays a description, not evidence: integration additionally needs the
  holdout sign test to favour the configuration with p < 0.2.
- **B vs A mixes the 10-Q data with retraining noise.** A is the old artifact; the
  control is not exported. The noise floor is measured at pair level as old vs
  control. Old is scored in ONNX on CPU and control in torch on GPU, so new is scored
  in both runtimes to bound the runtime difference. If B or D passes rule 2, the
  control is exported in a follow-up job and run as hybrid+control on dev before
  anything is recommended.
- **Error rows.** Rows with errors are dropped from scoring, so every comparison
  asserts n_errors = 0 for both sides.
- **Known, accepted overlaps,** to be stated in the results:
  - Dev (XOM) 10-K pairs are in the verifier's epoch-selection set, for all verifiers.
  - 12 MSFT/NVDA 10-Q training hypotheses are verbatim eval train-split claims,
    which inflates B on train. That is acceptable only because train is secondary.
- **Report names.** The corpus tag moves from c2289 to c3281 after ADBE/LLY were
  ingested; their chunks do not change any other company's retrieval. A is rerun at
  c3281 and must match its c2289 verdicts claim for claim. No comparison crosses tags.
