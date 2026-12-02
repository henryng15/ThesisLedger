# Eval report: `rerank_bge-base` · verify · split=train

- Run: 2026-12-02 14:21 UTC · commit `6cc904f` · 90 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 90 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.844 [0.767, 0.922] |
| macro-F1 | 0.846 [0.766, 0.917] |
| cited chunk holds gold evidence | 0.592 (of 49 judged) |
| quote contains gold patterns | 0.592 (of 49 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.6 s / 5.2 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 1.000 | 0.733 | 0.846 | 30 |
| contradicted | 0.893 | 0.833 | 0.862 | 30 |
| insufficient_evidence | 0.725 | 0.967 | 0.829 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 22 | 2 | 6 |
| contradicted | 0 | 25 | 5 |
| insufficient_evidence | 0 | 1 | 29 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 90 | 0.844 | 0.846 |
