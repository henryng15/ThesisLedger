# Eval report: `nli_zeroshot` · e2e · split=test

- Run: 2026-12-01 02:47 UTC · commit `de19746-dirty` · 100 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "nli_zeroshot", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/base", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.530 [0.430, 0.630] |
| macro-F1 | 0.518 [0.417, 0.621] |
| cited chunk holds gold evidence | 0.341 (of 41 judged) |
| latency per claim p50 / p95 | 3.7 s / 4.6 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.833 | 0.286 | 0.426 | 35 |
| contradicted | 0.468 | 0.629 | 0.537 | 35 |
| insufficient_evidence | 0.512 | 0.700 | 0.592 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 10 | 17 | 8 |
| contradicted | 1 | 22 | 12 |
| insufficient_evidence | 1 | 8 | 21 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.733 | 0.741 |
| xbrl | 85 | 0.494 | 0.470 |
