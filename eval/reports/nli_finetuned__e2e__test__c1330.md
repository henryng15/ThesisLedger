# Eval report: `nli_finetuned` · e2e · split=test

- Run: 2026-12-01 02:41 UTC · commit `3766d15-dirty` · 100 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "nli_finetuned", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.720 [0.630, 0.810] |
| macro-F1 | 0.717 [0.624, 0.802] |
| cited chunk holds gold evidence | 0.565 (of 46 judged) |
| latency per claim p50 / p95 | 3.8 s / 4.4 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.870 | 0.571 | 0.690 | 35 |
| contradicted | 0.719 | 0.657 | 0.687 | 35 |
| insufficient_evidence | 0.644 | 0.967 | 0.773 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 20 | 8 | 7 |
| contradicted | 3 | 23 | 9 |
| insufficient_evidence | 0 | 1 | 29 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.867 | 0.861 |
| xbrl | 85 | 0.694 | 0.688 |
