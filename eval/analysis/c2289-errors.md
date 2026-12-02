# Error analysis · hybrid · corpus c2289

Baseline: `hybrid_rrf`, k=5, fine-tuned NLI verifier, thresholds 0.5/0.5, reports
`eval/reports/hybrid__verify__{dev,train,test}__c2289.json` from `c308753`. Every
retrieved passage's scores are logged, so each number below can be recomputed.

**Which data decides what.** Directions are chosen on **dev** (XOM, 44 claims) and
**train** (MSFT, NVDA, 90 claims). The verifier was trained on pairs from the train
companies' 10-Ks, so its train scores are optimistic. Train is used only to check rules
that the model never learned, such as anything about 10-Q passages, which it never saw. **Test** (AAPL, V,
hand-written claims) had already been read for this analysis before any direction
was chosen, so every test number here is **exploratory**, not held-out.

## Is c1330 comparable with c2289?

Mostly yes. The 100 test claims and their labels are unchanged since the c1330 run
(`eval/datasets`, `claims.json`), the config is identical, and so is the model file.
The verdict logic in `verifier.py` is identical too: the only change since then
(`4d2e9fc`) is how the quote is cut, which does not affect the verdict.
The corpus was re-ingested between the runs, but its 10-K chunk count is still
exactly 1,330. Per-chunk identity with the old run cannot be confirmed. The old e2e
reports carry no verifier scores.

## Labels

`eval/audit_labels.py` checks whether `insufficient_evidence` labels survive the added
10-Qs, by line-item kind:

| Result | Claims |
|---|---|
| `future_period`: YTD in the corpus 10-Qs below the claimed full year, so the label holds | 31 |
| `future_period`: EPS, not additive, skipped | 4 |
| `future_period`: no YTD fact available, unknown | 1 |
| `past_period`: the year is reported by no corpus filing, so the label holds | 33 |

No label was found to be wrong. Two are close and worth knowing: NVDA income tax
(six-month YTD 23.40B against a 23.9B claim) and AAPL income tax (nine-month 21.64B
against 23.2B). Both still hold.

## Errors by cause

One cause per error, assigned in this order:
1. **interim, explicit**: the cited passage is from a 10-Q, says "three/six/nine months ended", carries no full-year marker, and the claim names a fiscal year.
2. **gold outside top-5**.
3. **gold present, verdict wrong**.
4. **non-gold passage drove the verdict** while gold was retrieved.
5. **unknown**.

A claim without gold evidence is never assigned a retrieval cause: it is unknown,
unless rule 1 applies.

| Cause | dev | train | test (exploratory) |
|---|---|---|---|
| gold outside top-5 | 6 | 25 | 16 |
| gold present, verdict wrong | 4 | 0 | 6 |
| interim period, explicit | 4 | 1 | 11 |
| 10-Q passage, period not explicit (unknown) | 3 | 0 | 0 |
| non-gold passage drove the verdict | 0 | 0 | 2 |
| unknown | 0 | 0 | 4 |
| **errors** | **17** | **26** | **39** |

What this shows, and what it does not:

- **On the selection data, retrieval misses dominate.** 31 of 43 dev and train errors
  have no passage holding the gold evidence in the top 5, and the verifier scores
  every passage near zero. Deeper k would not reach most of them: only 6 of 33 have
  gold at ranks 6-10 (`hybrid__retrieval__all__c2289`).
- **The interim-period failure is real but concentrated in test.** 10 of 10 test
  claims that went from `insufficient_evidence` to `contradicted` cite a 10-Q table for
  three, six or nine months. On dev, the same failure shows up in 4 explicit and 3
  unknown cases. In the unknown cases the period header was cut into the previous chunk,
  so the passage alone does not say which period its figures cover.
- **Correct labels often rest on the wrong passage.** Of the correct
  supported/contradicted verdicts on claims with gold evidence, 13 of 18 on dev, 22 of
  34 on train and 8 of 35 on test cite a passage that does not hold the gold
  evidence. Accuracy therefore overstates how often the system is right *for the right
  reason*. This is an observation, not a metric any decision below was made on.
- **Gold present, verdict wrong** (5 dev cases read by hand): one passage has lost
  its year header to chunking (operating cash flow, FY2024 to FY2025). The rest keep
  the header and fail elsewhere: a near-identical figure from another year (EPS 6.70
  read against a claimed 6.67), the "theoretical tax" line read as the tax expense,
  and the direction of a statement-of-equity comparison.

## Directions tried and stopped

All decided on dev + train, against criteria written before the run.

| Direction | Criterion | dev + train result | Decision |
|---|---|---|---|
| Period gate, variant A: a 10-Q passage that explicitly covers only an interim period cannot entail or contradict a fiscal-year claim | fixed ≥ 3x broken; no class F1 down > 0.03; no correct supported/contradicted made wrong | dev fixed 2 / broken 2; train fixed 0 / broken 6 | stopped, see `exp/period-gate` |
| Table-header context | ≥ 4 dev/train errors with the gold chunk retrieved but its year or unit header lost | 1 clear case, 1 partial | not built |
| Abstain when support and contradiction are both ≥ 0.9 from different passages | ≥ 3 dev/train cases where that conflict or a non-gold passage drove the verdict | 3 conflicts; the rule would fix 0 and break 2; 1 non-gold-driven error | not built |
