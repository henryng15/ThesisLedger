# Thresholds and calibration

All decisions are made on dev (XOM) and train (MSFT, NVDA) of corpus c2289. Train is
optimistic for the verifier, which trained on those companies' 10-K pairs.

## Decision thresholds: unchanged at 0.5 / 0.5

`eval/tune_thresholds.py` now searches a coarse grid (0.3-0.9, step 0.1). It breaks ties
toward the default rather than arbitrarily, reports how many verdicts each pair commits
to, and scores the chosen pair on a second, non-test report.

| | dev macro-F1 | dev correct | train macro-F1 |
|---|---|---|---|
| default (0.5, 0.5) | 0.618 | 27 / 44 | 0.707 |
| best on dev (0.6, 0.4), one of 4 tied pairs | 0.641 | 28 / 44 | 0.707 |

The criterion was ≥ 3 more correct dev claims, neighbours that agree, and train no
worse. The best pair gains one claim and leaves train unchanged, so the thresholds stay.
The surface is flat because the verifier's scores are saturated: most passages score
0.00 or ≥ 0.98, so moving a threshold between them changes almost nothing.

## Precision-coverage (verdict level)

Committed verdicts kept as the confidence bar rises (`eval/analyze.py coverage`):

| min confidence | dev kept | dev precision | train kept | train precision |
|---|---|---|---|---|
| 0.5 | 33 | 0.545 | 38 | 0.895 |
| 0.9 | 25 | 0.640 | 34 | 0.912 |
| 0.99 | 19 | 0.684 | 23 | 0.957 |

On a company the verifier never trained on, a verdict at confidence ≥ 0.99 is right
about two times in three. Confidence ranks verdicts weakly there; it is far from a
probability.

## Temperature scaling

**Passage level** (`calibration.py`). The 1,245 dev pairs from `ml/data/verifier/dev.jsonl`
are 10-K passages from XOM, PEP, CAT and ORCL. They were also used to pick the training
epoch, so these numbers are slightly optimistic. T is fitted by NLL on PEP+CAT and
evaluated on XOM+ORCL:

| held-out XOM+ORCL (563 pairs) | accuracy | NLL | ECE (15 bins) | mean confidence |
|---|---|---|---|---|
| T = 1 | 0.899 | 0.340 | 0.070 | 0.968 |
| T = 2.16 | 0.899 | 0.266 | 0.040 | 0.891 |

Reliability at T = 1: pairs scored 0.60-0.80 are right 36% of the time, and pairs
scored ≥ 0.99 are right 97% of the time. Most of the miscalibration sits in the middle
bins.

**Verdict level** (`temperature_verdicts.py`, rebuilt from logged passage probabilities;
thresholds unchanged):

| | dev mean conf | dev precision | train mean conf | train precision |
|---|---|---|---|---|
| T = 1 | 0.927 | 0.545 | 0.962 | 0.895 |
| T = 2.16 | 0.822 | 0.562 | 0.849 | 0.895 |

**What it does and does not fix.** At the passage level, on held-out companies, it
clearly helps: ECE falls from 0.070 to 0.040. At the verdict level on a new company, the
overconfidence shrinks from 0.38 to 0.26, but most of it remains. That remainder comes
from what the 10-K pairs never covered: retrieval misses and 10-Q passages. One
temperature cannot learn it. On train it tips the verifier slightly underconfident.

**Applied to the displayed confidence only.** `VERIFIER_DISPLAY_TEMPERATURE` (default
2.16) scales the number shown with a verdict. Thresholds keep using the raw
probabilities. A live dev run (`hybrid_t216`) changed 0 of 44 verdicts and 0 cited
chunks, and the mean displayed confidence fell from 0.927 to 0.811. An exploratory test
run changed 0 of 100 verdicts. Latency differences between these runs (p50 3.7-5.6 s for
the same config) are machine noise; the added work is one 5x3 array operation. `PIPELINE_VERSION`
moves to 5, so cached results do not show the old numbers. Set 1.0 to restore the raw
softmax.
