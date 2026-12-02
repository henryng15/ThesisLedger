# Eval report: `hybrid_newv` · verify · split=dev

- Run: 2026-12-02 07:52 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "hybrid_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.727 [0.591, 0.864] |
| macro-F1 | 0.722 [0.578, 0.850] |
| cited chunk holds gold evidence | 0.381 (of 21 judged) |
| quote contains gold patterns | 0.381 (of 21 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 6.0 s / 8.0 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.909 | 0.667 | 0.769 | 15 |
| contradicted | 0.800 | 0.533 | 0.640 | 15 |
| insufficient_evidence | 0.609 | 1.000 | 0.757 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 10 | 2 | 3 |
| contradicted | 1 | 8 | 6 |
| insufficient_evidence | 0 | 0 | 14 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.727 | 0.722 |
