# Eval report: `nli_finetuned` · verify · split=dev

- Run: 2026-12-01 02:35 UTC · commit `1993725-dirty` · 44 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "nli_finetuned", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.682 [0.545, 0.818] |
| macro-F1 | 0.668 [0.515, 0.802] |
| cited chunk holds gold evidence | 0.364 (of 22 judged) |
| latency per claim p50 / p95 | 4.1 s / 6.4 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.700 | 0.467 | 0.560 | 15 |
| contradicted | 0.750 | 0.600 | 0.667 | 15 |
| insufficient_evidence | 0.636 | 1.000 | 0.778 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 7 | 3 | 5 |
| contradicted | 3 | 9 | 3 |
| insufficient_evidence | 0 | 0 | 14 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.682 | 0.668 |
