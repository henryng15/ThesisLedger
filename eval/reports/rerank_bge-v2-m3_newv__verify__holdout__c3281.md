# Eval report: `rerank_bge-v2-m3_newv` · verify · split=holdout

- Run: 2026-12-02 15:38 UTC · commit `5923d82` · 86 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-v2-m3_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-v2-m3.jsonl", "ml/artifacts/reranker/scores_bge-v2-m3_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 86 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.895 [0.826, 0.953] |
| macro-F1 | 0.895 [0.823, 0.952] |
| cited chunk holds gold evidence | 0.891 (of 55 judged) |
| quote contains gold patterns | 0.891 (of 55 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.4 s / 3.7 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.900 | 0.900 | 0.900 | 30 |
| contradicted | 0.960 | 0.800 | 0.873 | 30 |
| insufficient_evidence | 0.839 | 1.000 | 0.912 | 26 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 27 | 1 | 2 |
| contradicted | 3 | 24 | 3 |
| insufficient_evidence | 0 | 0 | 26 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 86 | 0.895 | 0.895 |
