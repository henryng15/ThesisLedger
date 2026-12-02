# Eval report: `rerank_bge-base` · verify · split=dev

- Run: 2026-12-02 08:02 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.659 [0.523, 0.795] |
| macro-F1 | 0.662 [0.505, 0.790] |
| cited chunk holds gold evidence | 0.414 (of 29 judged) |
| quote contains gold patterns | 0.414 (of 29 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 6.8 s / 9.0 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.667 | 0.800 | 0.727 | 15 |
| contradicted | 0.529 | 0.600 | 0.562 | 15 |
| insufficient_evidence | 0.889 | 0.571 | 0.696 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 12 | 3 | 0 |
| contradicted | 5 | 9 | 1 |
| insufficient_evidence | 1 | 5 | 8 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.659 | 0.662 |
