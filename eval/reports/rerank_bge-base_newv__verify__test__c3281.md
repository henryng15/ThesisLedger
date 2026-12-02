# Eval report: `rerank_bge-base_newv` · verify · split=test

- Run: 2026-12-02 15:50 UTC · commit `5923d82-dirty` · 100 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.720 [0.630, 0.800] |
| macro-F1 | 0.716 [0.622, 0.799] |
| cited chunk holds gold evidence | 0.804 (of 46 judged) |
| quote contains gold patterns | 0.804 (of 46 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.3 s / 3.9 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.880 | 0.629 | 0.733 | 35 |
| contradicted | 0.769 | 0.571 | 0.656 | 35 |
| insufficient_evidence | 0.612 | 1.000 | 0.759 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 22 | 6 | 7 |
| contradicted | 3 | 20 | 12 |
| insufficient_evidence | 0 | 0 | 30 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.667 | 0.630 |
| xbrl | 85 | 0.729 | 0.726 |
