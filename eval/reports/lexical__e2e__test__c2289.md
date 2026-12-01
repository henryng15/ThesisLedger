# Eval report: `lexical` · e2e · split=test

- Run: 2026-12-01 04:24 UTC · commit `c0e8f11` · 100 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "lexical", "retriever": {"k": 5, "max_k": 10, "strategy": "lexical"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.550 [0.460, 0.660] |
| macro-F1 | 0.557 [0.463, 0.662] |
| cited chunk holds gold evidence | 0.946 (of 37 judged) |
| latency per claim p50 / p95 | 2.2 s / 2.4 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.857 | 0.514 | 0.643 | 35 |
| contradicted | 0.548 | 0.486 | 0.515 | 35 |
| insufficient_evidence | 0.417 | 0.667 | 0.513 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 18 | 5 | 12 |
| contradicted | 2 | 17 | 16 |
| insufficient_evidence | 1 | 9 | 20 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.600 | 0.568 |
| xbrl | 85 | 0.541 | 0.547 |
