# Eval report: `rerank_bge-base_newv` · verify · split=holdout

- Run: 2026-12-02 15:10 UTC · commit `5923d82` · 86 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 86 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.860 [0.779, 0.930] |
| macro-F1 | 0.860 [0.777, 0.930] |
| cited chunk holds gold evidence | 0.833 (of 54 judged) |
| quote contains gold patterns | 0.833 (of 54 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.8 s / 5.4 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.862 | 0.833 | 0.847 | 30 |
| contradicted | 0.920 | 0.767 | 0.836 | 30 |
| insufficient_evidence | 0.812 | 1.000 | 0.897 | 26 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 25 | 2 | 3 |
| contradicted | 4 | 23 | 3 |
| insufficient_evidence | 0 | 0 | 26 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 86 | 0.860 | 0.860 |
