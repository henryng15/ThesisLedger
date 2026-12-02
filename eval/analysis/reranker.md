# Cross-encoder reranking of the hybrid candidates · corpus c2289

Branch `exp/reranker`, from `exp/eval-instrumentation`. The verifier, its thresholds and
the corpus are unchanged throughout. Choices are made on **dev** (XOM). **Train** (MSFT,
NVDA) is a secondary check and is optimistic, because the verifier trained on those
companies' 10-K pairs. **Test** had already been read and is reported once, as
exploratory.

## 1. Is the gold evidence among the candidates at all?

Production `hybrid_rrf` fuses dense[:30] and lexical[:30] by reciprocal rank and cuts to
5. The candidate set is therefore a union of up to 60 chunks (median 50), not a ranked
top-50 list. `candidate_pool.py` rebuilds it exactly, with dense and lexical ranked to
depth 100.

| claims missing gold in the top 5 | dev | train | test (expl.) |
|---|---|---|---|
| missing | 19 of 30 | 46 of 60 | 22 of 60 |
| of which gold is in the pool-30 union | 13 | 31 | 17 |
| of which gold is in the pool-50 union | 16 | 39 | 21 |

Two thirds or more of the misses are a ranking problem, not a recall problem, so a
reranker has room to help. Gold is a string match, so a valid passage without the exact
figure would be missed. These numbers are approximate.

## 2. Off-the-shelf rerankers (scores computed on a rented A40)

`ml/reranker/score.py` scored all 18,733 (claim, candidate) pairs. The job ran a smoke
pass first, used one A40 for 9.7 minutes and cost about $0.10; the pod was terminated
and `status` shows no pods. Models: BAAI/bge-reranker-v2-m3 (568M),
BAAI/bge-reranker-base (278M) and cross-encoder/ms-marco-MiniLM-L-6-v2 (22M), at fp16
with max_length 512.

**Retrieval, offline** (`rerank_offline.py`, success@5 and MRR on claims with gold):

| | dev S@5 | dev MRR | train S@5 | test S@5 (expl.) |
|---|---|---|---|---|
| hybrid (baseline) | 0.367 | 0.215 | 0.233 | 0.633 |
| bge-v2-m3, pool 30 | **0.767** (+12 / −0) | **0.611** | 0.467 (+15 / −1) | 0.767 |
| bge-v2-m3, pool 50 | 0.767 | 0.632 | 0.567 | 0.783 |
| bge-base, pool 30 | 0.633 (+9 / −1) | 0.457 | 0.550 | 0.650 |
| MiniLM-L6, pool 30 | 0.433 | 0.327 | 0.317 | 0.667 |

On dev, bge-v2-m3 is clearly best, and pool 50 adds nothing to success@5 over pool 30.
On train, bge-base and pool 50 do better. That disagreement is part of why the
retrieval numbers alone decide nothing.

**Verdicts, same verifier** (eval-only hook: `retriever.rerank` in the config reorders
the live pool-30 union by the stored scores):

| dev (44) | macro-F1 | acc | fixed / broken | cited chunk holds gold | correct and cites gold |
|---|---|---|---|---|---|
| hybrid | 0.618 | 0.614 | — | 0.286 | 5 / 30 |
| bge-v2-m3 | 0.665 | 0.659 | 6 / 4 (p = 0.75) | 0.500 | 13 / 30 |
| bge-base | 0.662 | 0.659 | 5 / 3 (p = 0.73) | 0.414 | — |

| secondary and exploratory | macro-F1 | fixed / broken | cited chunk holds gold |
|---|---|---|---|
| train, hybrid → bge-v2-m3 | 0.707 → 0.823 | 12 / 2 (p = 0.013) | 0.316 → 0.511 |
| test (expl.), hybrid → bge-v2-m3 | 0.615 → 0.653 | 11 / 7 (p = 0.48) | 0.711 → 0.824 |

Per class on dev, bge-v2-m3 raises supported precision from 0.61 to 0.73 and
contradicted recall from 0.47 to 0.73. NEI recall falls from 0.64 to 0.50.

**Reading the changed dev verdicts by hand** (`compare_citations.py`):

- **6 fixed.** Four are real fixes: the reranked citation is the right line item and
  period (the balance sheet with year-end 2025 cash, the income statement with the tax
  line, the balance sheet with total liabilities). Two are the right label from an
  unrelated passage (a ROCE table, a lease note).
- **4 broken.** Two are `future_period` claims: the reranker now surfaces the relevant
  10-Q year-to-date table, and the verifier reads it as a contradiction, which is the
  known interim-period failure. The other two were right before on an unrelated passage
  and cite an unrelated passage again.

**Where the dev errors move** (`EVAL_CONFIG=... causes.py`): with the reranker, gold
outside the top 5 drops from 6 errors to 2, while interim-period errors rise from 4 to
7. Once the right evidence is retrieved, the binding constraint on a new company is the
verifier. On train, all 16 remaining errors are retrieval misses.

## Decision

- **Retrieval: the reranker clearly works.** On dev it adds +12 / −0 gold passages to
  the top 5, doubles MRR, and nearly triples the claims that are both correct and
  cited to gold evidence (5 → 13 of 30).
- **Verdict: below the bar.** The criterion was fixed ≥ 3x broken on dev. The result is
  6 / 4 (+2 net, macro-F1 +0.047), with intervals that overlap heavily. Dev is one
  company with 44 claims and cannot separate this from noise. Train agrees in direction
  but is optimistic, and test was not used to choose.
- **Cost not measured on CPU.** Reranking a median of 50 candidates per claim with a
  568M XLM-R-large model is an estimated ~1 s per pair on this CPU, so roughly 50 s per
  claim. That is an estimate scaled from the verifier's measured 380 ms per pair at 184M
  parameters. It is not a measurement, and it would need an ONNX export on a pod before
  it is believed. bge-base would be about a third of that. On the A40, scoring took
  about 0.4 s per claim.

## Not done, and why

- **Fine-tuning the reranker.** On dev only 2 retrieval misses remain after reranking.
  The errors that remain sit in the verifier, chiefly interim-period passages, and a
  better reranker cannot fix those. Revisit only if a larger dev set shows retrieval
  misses again.
- **Retraining the verifier.** Out of scope this round. The evidence above is the case
  for it: neutral pairs of a fiscal-year claim against 10-Q interim passages, from
  train companies only, run on RunPod.
- **Product integration** (an ONNX reranker in `search.retrieve`). Not justified while
  the verdict gain is within noise and the CPU cost is likely tens of seconds per claim.

## Reproduce

```bash
python eval/analysis/candidate_pool.py dev train test --human --out ml/data/reranker/pools.jsonl
# on a pod: python ml/reranker/score.py --smoke && python ml/reranker/score.py   (see scripts/runpod_job.py)
python eval/analysis/rerank_offline.py ml/data/reranker/pools.jsonl ml/artifacts/reranker/scores_*.jsonl
python eval/runner.py --stage verify --config eval/configs/rerank_bge-v2-m3.yaml --split dev
```

`ml/data/` and `ml/artifacts/` are git-ignored, so the pools (32 MB) and the score files
(about 1 MB each) are not committed. Without them, the rerank reports can be reproduced
only by rerunning the two commands above.
