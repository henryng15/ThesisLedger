# Eval report: `rerank_bge-base_ctrl` · verify · split=holdout

- Run: 2026-12-02 15:29 UTC · commit `5923d82` · 86 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base_ctrl", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_control_export/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 86 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.779 [0.698, 0.860] |
| macro-F1 | 0.771 [0.673, 0.855] |
| cited chunk holds gold evidence | 0.707 (of 58 judged) |
| quote contains gold patterns | 0.707 (of 58 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.4 s / 3.7 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.818 | 0.900 | 0.857 | 30 |
| contradicted | 0.694 | 0.833 | 0.758 | 30 |
| insufficient_evidence | 0.882 | 0.577 | 0.698 | 26 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 27 | 2 | 1 |
| contradicted | 4 | 25 | 1 |
| insufficient_evidence | 2 | 9 | 15 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 86 | 0.779 | 0.771 |
