# Eval report: `hybrid_ctrl` · verify · split=holdout

- Run: 2026-12-02 15:24 UTC · commit `5923d82` · 86 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "hybrid_ctrl", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_control_export/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 86 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.779 [0.686, 0.860] |
| macro-F1 | 0.770 [0.662, 0.855] |
| cited chunk holds gold evidence | 0.630 (of 54 judged) |
| quote contains gold patterns | 0.630 (of 54 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.3 s / 3.6 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.828 | 0.800 | 0.814 | 30 |
| contradicted | 0.771 | 0.900 | 0.831 | 30 |
| insufficient_evidence | 0.727 | 0.615 | 0.667 | 26 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 24 | 1 | 5 |
| contradicted | 2 | 27 | 1 |
| insufficient_evidence | 3 | 7 | 16 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 86 | 0.779 | 0.770 |
