# Eval report: `hybrid` · e2e · split=test

- Run: 2026-12-01 03:18 UTC · commit `0b2e58b-dirty` · 100 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.730 [0.640, 0.810] |
| macro-F1 | 0.727 [0.641, 0.808] |
| cited chunk holds gold evidence | 0.826 (of 46 judged) |
| latency per claim p50 / p95 | 3.7 s / 4.7 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.875 | 0.600 | 0.712 | 35 |
| contradicted | 0.742 | 0.657 | 0.697 | 35 |
| insufficient_evidence | 0.644 | 0.967 | 0.773 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 21 | 7 | 7 |
| contradicted | 3 | 23 | 9 |
| insufficient_evidence | 0 | 1 | 29 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.867 | 0.861 |
| xbrl | 85 | 0.706 | 0.702 |
