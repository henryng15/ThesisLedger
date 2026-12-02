# Eval report: `hybrid` · verify · split=train

- Run: 2026-12-02 08:16 UTC · commit `6cc904f` · 90 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "hybrid", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 90 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.711 [0.622, 0.811] |
| macro-F1 | 0.707 [0.608, 0.803] |
| cited chunk holds gold evidence | 0.316 (of 38 judged) |
| quote contains gold patterns | 0.316 (of 38 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.5 s / 5.0 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 1.000 | 0.533 | 0.696 | 30 |
| contradicted | 0.818 | 0.600 | 0.692 | 30 |
| insufficient_evidence | 0.577 | 1.000 | 0.732 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 16 | 4 | 10 |
| contradicted | 0 | 18 | 12 |
| insufficient_evidence | 0 | 0 | 30 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 90 | 0.711 | 0.707 |
