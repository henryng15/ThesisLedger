# Eval report: `hybrid_k10` · verify · split=dev

- Run: 2026-12-01 03:25 UTC · commit `0b2e58b-dirty` · 44 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid_k10", "retriever": {"k": 10, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.773 [0.636, 0.886] |
| macro-F1 | 0.774 [0.644, 0.881] |
| cited chunk holds gold evidence | 0.393 (of 28 judged) |
| latency per claim p50 / p95 | 6.3 s / 8.1 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.667 | 0.667 | 0.667 | 15 |
| contradicted | 0.786 | 0.733 | 0.759 | 15 |
| insufficient_evidence | 0.867 | 0.929 | 0.897 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 10 | 3 | 2 |
| contradicted | 4 | 11 | 0 |
| insufficient_evidence | 1 | 0 | 13 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.773 | 0.774 |
