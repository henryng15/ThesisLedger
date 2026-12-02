# Eval report: `hybrid_newv` · verify · split=train

- Run: 2026-12-02 14:15 UTC · commit `6cc904f` · 90 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "hybrid_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 90 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.533 [0.433, 0.633] |
| macro-F1 | 0.500 [0.386, 0.611] |
| cited chunk holds gold evidence | 0.600 (of 20 judged) |
| quote contains gold patterns | 0.600 (of 20 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.5 s / 5.0 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 1.000 | 0.333 | 0.500 | 30 |
| contradicted | 0.800 | 0.267 | 0.400 | 30 |
| insufficient_evidence | 0.429 | 1.000 | 0.600 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 10 | 2 | 18 |
| contradicted | 0 | 8 | 22 |
| insufficient_evidence | 0 | 0 | 30 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 90 | 0.533 | 0.500 |
