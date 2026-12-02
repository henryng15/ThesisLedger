# Eval report: `hybrid_newv` · verify · split=holdout

- Run: 2026-12-02 15:15 UTC · commit `5923d82` · 86 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "hybrid_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 86 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.826 [0.733, 0.895] |
| macro-F1 | 0.827 [0.735, 0.898] |
| cited chunk holds gold evidence | 0.894 (of 47 judged) |
| quote contains gold patterns | 0.894 (of 47 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.4 s / 4.3 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.957 | 0.733 | 0.830 | 30 |
| contradicted | 0.958 | 0.767 | 0.852 | 30 |
| insufficient_evidence | 0.667 | 1.000 | 0.800 | 26 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 22 | 1 | 7 |
| contradicted | 1 | 23 | 6 |
| insufficient_evidence | 0 | 0 | 26 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 86 | 0.826 | 0.827 |
