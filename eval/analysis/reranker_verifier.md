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
- **test** (AAPL, V; 100 claims, 15 of them hand-written): already read, exploratory.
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

---

# Results

All pipeline numbers are at corpus `c3281`. A, rerun at c3281, matches its c2289 verdicts
and citations claim for claim on dev, train and test, so earlier reports stay valid.
Every compared report has n_errors = 0.

## Data built for this round

- **10-Q training pairs** (`ml/verifier/build_10q_data.py`): 1,853 pairs from 38 10-Qs
  of 19 training companies:
  - interim value: 378 entail, 378 contradict
  - interim comparison: 148 + 148
  - period-end balance: 180 + 180
  - fiscal-year claim against an interim-only passage: 441 neutral
- **pairdev:** 305 pairs from PEP, CAT and ORCL, never trained on.
- **Label checks:**
  - My manual sample of 42 found 1 clear error and 1 doubtful pair. The error was a
    3-digit tax figure matching "634 warehouses"; dollar figures under 1,000 are now
    refused.
  - The independent review's sample of 36 found 0 clear errors (95% upper bound about
    8%), with about 9% of premises not naming the line item, mostly synonyms.
- **Holdout:** ADBE and LLY, 10-K plus two 10-Qs each, ingested into the shared DB with
  embeddings for the new chunks only. 86 XBRL claims (after one ambiguous label was
  removed); 8 of 8 spot-checked by hand were correct.

## Verifier at pair level (same pairs; old in ONNX, control and new in torch)

| set | old | control | new | note |
|---|---|---|---|---|
| 10-K, 4 companies never trained on (`dev.jsonl`, 1,245) | 0.861 | 0.852 | 0.861 | rule 1 passes: no loss on 10-K |
| 10-Q pairdev (305) | 0.675 | 0.672 | **0.950** | annual-vs-interim neutral: 0.30 → 0.97 |
| XOM 10-K gold pairs (155) | 0.784 | 0.762 | 0.835 | |
| XOM 10-Q (50) | 0.687 | 0.719 | 0.933 | |

Macro-F1 values.

Noise floors:
- new in torch vs new in ONNX disagree on 1-3 argmaxes per few hundred pairs.
- Two same-seed control retrains disagree on 18 of 319 XOM pairs and 38 of 1,245 10-K
  pairs. Retraining alone is a real source of change.
- pairdev is built by the same templates the new verifier trained on, so its 0.95 is
  largely in-distribution.

**A shortcut risk: plausible, mixed evidence.** The neutral training pairs exclude passages with
a full-year marker by construction. The new verifier returns `neutral` on 10-K gold
pairs that lack such a marker more often than the control does:

| set | new | control | n |
|---|---|---|---|
| test | 0.11 | 0.04 | 100 |
| holdout | 0.20 | 0.13 | 61 |
| `dev.jsonl` | 0.10 | 0.11 | — |

Paired discordant pairs: test 7/0 (p = 0.02), holdout 6/2 (p = 0.29), `dev.jsonl`
8/13, XOM 1/8 (new is *less* neutral, p = 0.04). One set supports it, one weakly, one
is null and one is reversed. Two same-seed controls already differ on 18 of 319 XOM
pairs. The risk is plausible, not established.

## Pipeline: dev (XOM, 44 claims) - selection

| config | S@5 | macro-F1 [95% CI] | F1 sup/con/nei | commits | vs A fixed/broken (p) | cites gold* | right + gold* |
|---|---|---|---|---|---|---|---|
| A hybrid + old | 0.40 | 0.618 [0.46, 0.75] | 0.67/0.47/0.72 | 33 | — | 0.29 | 5/30 |
| hybrid + control | 0.40 | 0.687 [0.53, 0.81] | 0.71/0.58/0.77 | 32 | 3/0 (0.25) | 0.29 | 5/30 |
| B hybrid + new | 0.40 | 0.722 [0.58, 0.85] | 0.77/0.64/0.76 | 21 | 9/4 (0.27) | 0.38 | 7/30 |
| C bge-base + old | 0.60 | 0.662 [0.51, 0.79] | 0.73/0.56/0.70 | 35 | 5/3 (0.73) | 0.41 | 10/30 |
| C bge-v2-m3 + old | 0.77 | 0.665 [0.51, 0.80] | 0.73/0.59/0.67 | 37 | 6/4 (0.75) | 0.50 | 13/30 |
| bge-base + control | 0.60 | 0.708 [0.56, 0.83] | 0.75/0.65/0.73 | 36 | 7/3 (0.34) | 0.43 | 10/30 |
| **D bge-base + new** | 0.60 | **0.859** [0.75, 0.95] | 0.90/0.77/0.90 | 27 | **14/3 (0.01)** | 0.52 | 13/30 |
| D bge-v2-m3 + new | 0.77 | 0.841 [0.72, 0.94] | 0.80/0.76/0.97 | 29 | 13/3 (0.02) | 0.59 | 16/30 |

\*Gold-string proxies: a passage without the exact figure can still be valid evidence.
One dev fix cites "Income tax expense ... was $11.5 billion compared to $13.8 billion in
2024", which the proxy scores as non-gold.

**Applying the rule:**
- Only the two Ds pass (fixed − broken ≥ 4 and fixed ≥ 3x broken). **D with bge-base is
  chosen** on the higher dev macro-F1 (0.859 vs 0.841); the tie rule (38 vs 37 correct)
  would pick it too.
- Against its own noise control (bge-base + control), D is 10/3 (p = 0.09). But 6 of
  the 10 fixes are "fiscal year not yet reported" claims; without that family it is
  4/3 (see Revised conclusion).
- B against hybrid + control is 7/5: no clear effect without the reranker.

**By claim family (dev):**
- The new verifier fixes "fiscal year not yet reported" claims from 2/7 to 7/7.
- Reranker + new verifier improve value and comparison-supported claims.
- Comparison-contradicted claims stay weak at 3-4 of 8 in every configuration.
- By hand, of the 14 fixed: 11 are real, 3 are right on an unrelated passage. Of the
  3 broken: 1 is a real loss (an abstention with gold in the top 5), and 2 had been
  right on an unrelated passage.

## Pipeline: train (MSFT, NVDA, 90) - secondary, and it disagrees

| config | macro-F1 | vs A fixed/broken | commits | right + gold* |
|---|---|---|---|---|
| A | 0.707 | — | 38 | 12/60 |
| B | 0.500 | 0/16 | 20 | 12/60 |
| C bge-base | 0.846 | 13/1 | 50 | 29/60 |
| D bge-base | 0.773 | 12/7 | 43 | 29/60 |

- Of B's 16 broken, 15 had been right on a passage without the gold evidence, and gold
  was not in the top 5. The new verifier abstains there instead. Grounding counts that
  as a gain; the verdict metric counts it as a loss.
- The remaining case, and one of D's, are abstentions on a 10-K gold passage (NVIDIA
  fiscal-year comparisons), consistent with the shortcut risk above.
- Train is optimistic for every verifier, and B saw 12 of these claims verbatim as 10-Q
  training hypotheses. Even so, it does not support the new verifier without a reranker.

## Pipeline: holdout (ADBE, LLY, 86) - run once, after the choice

| config | S@5 | macro-F1 [95% CI] | F1 sup/con/nei | commits | vs A fixed/broken (p) | cites gold* | right + gold* |
|---|---|---|---|---|---|---|---|
| A hybrid + old | 0.77 | 0.770 [0.66, 0.85] | 0.81/0.83/0.67 | 64 | — | 0.67 | 35/60 |
| hybrid + control | 0.77 | 0.770 | 0.81/0.83/0.67 | 64 | 0/0 | 0.63 | 33/60 |
| B hybrid + new | 0.77 | 0.827 [0.73, 0.90] | 0.83/0.85/0.80 | 47 | 12/8 (0.50) | 0.89 | 41/60 |
| C bge-base + old | 0.85 | 0.772 | 0.87/0.75/0.70 | 69 | 4/4 (1.00) | 0.72 | 41/60 |
| bge-base + control | 0.85 | 0.771 | 0.86/0.76/0.70 | 69 | 4/4 | 0.71 | 40/60 |
| **D bge-base + new (chosen)** | 0.85 | **0.860** [0.78, 0.93] | 0.85/0.84/0.90 | 54 | **15/8 (0.21)** | 0.83 | 44/60 |
| C bge-v2-m3 + old | 0.90 | 0.721 | 0.82/0.72/0.62 | 70 | 3/7 (0.34) | 0.72 | 41/60 |
| D bge-v2-m3 + new | 0.90 | 0.895 [0.82, 0.95] | 0.90/0.87/0.91 | 55 | 14/4 (0.03) | 0.89 | 49/60 |

**Holdout limitations:**
- Before the pipeline ran on holdout, its pair-level verifier scores were looked at for
  the shortcut diagnosis, and its hybrid retrieval statistics were looked at earlier.
  The configuration had been fixed on dev before either. Neither was used to change it,
  but holdout is not untouched.
- It covers two companies and 86 template-generated claims.
- Its largest gain, "fiscal year not yet reported" (3/13 → 13/13), is the claim family
  whose neutral template the 10-Q training data mirrors. It measures a learned pattern
  more than general reading.
- D with bge-v2-m3 scores highest here, but it was not the dev choice and fails the
  latency bar. It is reported, not re-selected.

**Chosen D vs A on holdout, read by hand:**
- **About 13 of 15 fixes are real:** 10 future-period abstentions, a fiscal-year-end
  total-assets claim proven by the prior-year column of a 10-Q balance sheet, and
  fiscal-2023 cash-flow and tax claims now cited to the right table.
- **5 of 8 broken are real losses** of verdicts A had right on a gold-cited passage:
  - the new verifier abstains with gold in the top 5 (Adobe cash, Adobe revenue
    increase, Adobe fiscal-2023 cost of revenue)
  - it reads "Cost of services and other revenue decreased" as operating income
  - the reranker pushes Lilly's cash-flow table out of the top 5
- The other 3 had been right on passages without the gold evidence. They include the
  two Adobe cost-of-revenue comparisons, now wrong through the same "cost of services"
  sentence.
- By family: the new verifier lowers comparison-contradicted from 16/16 to 12/16 and
  comparison-supported from 14/16 to 13/16, while fixing the 10 future-period claims.
  It trades comparison reading for period discipline.

## Pipeline: test (AAPL, V, 100) - exploratory only, already read in earlier rounds

| config | S@5 | macro-F1 [95% CI] | vs A fixed/broken (p) | commits | cites gold* | right + gold* |
|---|---|---|---|---|---|---|
| A | 0.62 | 0.615 [0.52, 0.71] | — | 61 | 0.71 | 27/60 |
| D bge-base + new | 0.67 | 0.716 [0.62, 0.80] | 18/7 (0.04) | 51 | 0.80 | 32/60 |

- 10 of the 18 fixes are "fiscal year not yet reported" claims (3/13 → 13/13).
- On the **15 hand-written claims**, the only natural-language claims in any split, D
  is right on 10 against A's 11: no gain where the templates do not reach.

## Latency and memory (CPU, 4 threads, ONNX fp32, 10 dev claims, real pool-30 unions)

| | per claim p50 | p95 | ms/pair | peak RSS | ONNX vs GPU ranking |
|---|---|---|---|---|---|
| bge-reranker-base (official ONNX) | 17.1 s | 18.0 s | 317 | 2.19 GB | top-5 overlap 1.00, rank corr 1.000 |
| bge-reranker-v2-m3 (exported on a pod, checked < 1e-3 vs torch) | 60.7 s | 67.1 s | 1,150 | 2.47 GB | 1.00 / 1.000 |

The verifier and retrieval add about 3.5 s p50. D with bge-base costs about 21 s per
claim p50, and about 23 s p95 if the two p95s are summed. D with bge-v2-m3 costs about
65 s. Report latencies exclude the reranker because its scores were precomputed.

## Decision against the pre-registered rule

| rule | D bge-base |
|---|---|
| 1. 10-K ability kept (new vs control, `dev.jsonl`) | ✅ 0.861 vs 0.852 |
| 2. dev: fixed − broken ≥ 4 and fixed ≥ 3x broken | ✅ 14/3; 10/3 against its own control |
| 4a. holdout fixed ≥ broken | ✅ 15/8 |
| 4b. holdout sign test p < 0.2 | ❌ p = 0.21 |
| 4c. CPU p95 < 30 s | ✅ about 23 s (composed) |

**Not integrated.** See the revised conclusion below; the first wording here called D
"promising" overall, which the family breakdown does not support.

## Cost

| job | GPU | time | cost |
|---|---|---|---|
| reranker scoring (previous round) | A40 | 9.7 min | $0.10 |
| holdout scoring, ONNX export, two verifiers | A40 | 67 min | $0.66 |
| control retrain with export | A40 | **390 min** | **$3.84** |

The control job's command ran for about 50 minutes; the pod was alive for about 5.5
hours before the command started. `--max-minutes` bounds only the command (the
`timeout` wraps `--cmd`), and `--setup` and the SSH/boot wait are outside it. The cause
was not determined: the machine running the launcher may have been suspended while the
pod kept billing, or `pip install` may have stalled. No pod is left (`status`: no pods);
the balance is $0.68.

**Fix before the next job:** put a lifetime limit on the pod side, not only around the
command.

---

# Revised conclusion (after an independent review of the conclusions)

A second read-only review checked every table against the reports (all match) and the
commit timeline (the rule and its amendment precede every B/D result; nothing was
re-chosen after holdout or test). It found the interpretation too favourable to D. The
points below were verified with the same reports before being written here.

## The net gain is one claim family

Paired flips of the chosen D (bge-base + new verifier), with and without the
"fiscal year not yet reported" (`future_period`) claims:

| comparison | all claims | without future_period |
|---|---|---|
| dev: D vs A | 14/3 (p = 0.01) | 9/3 (p = 0.15) |
| dev: D vs bge-base + control | 10/3 (p = 0.09) | 4/3 (p = 1.00) |
| holdout: D vs A | 15/8 (p = 0.21) | **5/8** (p = 0.58) |
| holdout: D vs bge-base + control | 13/6 (p = 0.17) | **2/6** (p = 0.29) |
| test (expl.): D vs A | 18/7 (p = 0.04) | 8/7 (p = 1.00) |
| train: D vs C bge-base (only the verifier differs) | **1/8** (p = 0.04) | 1/8 |

- **What the 10-Q verifier adds beyond retraining is the future_period family:** 2/7 →
  7/7 on dev, 3/13 → 13/13 on holdout and on test.
- On every other family it is neutral on dev and negative on holdout (2/6 against its
  own control).
- On train, behind the same reranker, it loses 8 verdicts and fixes 1. The losses are
  in comparisons: comparison-contradicted 15 → 12, comparison-supported 12 → 9. That
  happens on the very companies it trained on, though without a train control it
  includes retraining noise.
- This is the clearest evidence for "it trades comparison reading for period
  discipline". Earlier, the train disagreement was put down mainly to abstentions on
  retrieval misses; that explains B, not D.

**Headline:** the 10-Q fine-tune is a fix for one template family, with neutral to
negative effects elsewhere. It is not a general improvement in reading evidence, and
it does nothing for the 15 hand-written claims (10 right against A's 11).

## Limitations added

- **Thresholds and calibration.** Thresholds stayed at 0.5 while the new verifier
  commits fewer verdicts (dev 33 → 27, holdout 64 → 54, test 61 → 51). Part of every
  difference is calibration, not reading.
- **Single seed** for the new verifier. Two same-seed control runs already differ on
  about 6% of XOM pairs.
- **Winner's curse.** Dev p = 0.01 is the best of three new candidates.
- **Template overlap.** Every XBRL split shares claim templates with the 10-Q training
  hypotheses, not only future_period.
- **Holdout timing.** Holdout pair scores were written by the GPU job at 02:10, before
  dev selection. That they were first read after selection is my account and cannot
  be checked from the files. The choice was not committed before the holdout run,
  although it follows mechanically from the dev reports committed first.
- **This holdout is spent.** Any later decision needs new holdout companies.
- **Latency.** The p95 comes from 10 claims with no concurrent database or Ollama load.

## Decision

- **Keep the baseline (A).**
- Do not integrate D, the 10-Q verifier, or a reranker alone:
  - C did not pass on dev (5/3) and was flat on holdout (4/4).
  - bge-v2-m3 costs about 61 s per claim on CPU.
- The pre-registered procedure was followed and reached "not integrated" on its own.
  The family breakdown removes the case for calling D a near miss.

## Next step, if any (no new training)

The one real gain — abstaining on a fiscal year the newest filing cannot yet report —
might not need a model at all. A pre-registered, dev-first comparison:

- the old verifier, plus a **claim-level** rule: "the claim names a fiscal year that
  ends after the newest filing's period end → insufficient_evidence".
- `period_end` is already on every logged passage.
- This differs from the passage-level period gate stopped in `c2289-errors.md`.

It would test whether the future_period fix can be had without the cost to comparison
reading. It needs new holdout companies to confirm.
