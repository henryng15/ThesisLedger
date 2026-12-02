# Eval report: `rerank_bge-v2-m3` · verify · split=holdout

- Run: 2026-12-02 15:34 UTC · commit `5923d82` · 86 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-v2-m3", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-v2-m3.jsonl", "ml/artifacts/reranker/scores_bge-v2-m3_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 86 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.733 [0.640, 0.826] |
| macro-F1 | 0.721 [0.622, 0.810] |
| cited chunk holds gold evidence | 0.719 (of 57 judged) |
| quote contains gold patterns | 0.719 (of 57 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.4 s / 3.7 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.806 | 0.833 | 0.820 | 30 |
| contradicted | 0.641 | 0.833 | 0.725 | 30 |
| insufficient_evidence | 0.812 | 0.500 | 0.619 | 26 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 25 | 3 | 2 |
| contradicted | 4 | 25 | 1 |
| insufficient_evidence | 2 | 11 | 13 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 86 | 0.733 | 0.721 |
