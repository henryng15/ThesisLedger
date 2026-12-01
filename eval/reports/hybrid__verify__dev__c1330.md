# Eval report: `hybrid` · verify · split=dev

- Run: 2026-12-01 03:21 UTC · commit `0b2e58b-dirty` · 44 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.750 [0.614, 0.864] |
| macro-F1 | 0.742 [0.605, 0.858] |
| cited chunk holds gold evidence | 0.500 (of 26 judged) |
| latency per claim p50 / p95 | 3.7 s / 4.7 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.688 | 0.733 | 0.710 | 15 |
| contradicted | 0.800 | 0.533 | 0.640 | 15 |
| insufficient_evidence | 0.778 | 1.000 | 0.875 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 11 | 2 | 2 |
| contradicted | 5 | 8 | 2 |
| insufficient_evidence | 0 | 0 | 14 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.750 | 0.742 |
