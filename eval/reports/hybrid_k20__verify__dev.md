# Eval report: `hybrid_k20` · verify · split=dev

- Run: 2026-12-01 03:32 UTC · commit `fe38dee-dirty` · 44 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid_k20", "retriever": {"k": 20, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.773 [0.636, 0.886] |
| macro-F1 | 0.781 [0.651, 0.888] |
| cited chunk holds gold evidence | 0.433 (of 30 judged) |
| latency per claim p50 / p95 | 9.9 s / 10.6 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.632 | 0.800 | 0.706 | 15 |
| contradicted | 0.769 | 0.667 | 0.714 | 15 |
| insufficient_evidence | 1.000 | 0.857 | 0.923 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 12 | 3 | 0 |
| contradicted | 5 | 10 | 0 |
| insufficient_evidence | 2 | 0 | 12 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.773 | 0.781 |
