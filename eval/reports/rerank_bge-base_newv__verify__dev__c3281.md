# Eval report: `rerank_bge-base_newv` · verify · split=dev

- Run: 2026-12-02 08:10 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.864 [0.750, 0.955] |
| macro-F1 | 0.859 [0.747, 0.952] |
| cited chunk holds gold evidence | 0.519 (of 27 judged) |
| quote contains gold patterns | 0.519 (of 27 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.8 s / 5.3 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.875 | 0.933 | 0.903 | 15 |
| contradicted | 0.909 | 0.667 | 0.769 | 15 |
| insufficient_evidence | 0.824 | 1.000 | 0.903 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 14 | 1 | 0 |
| contradicted | 2 | 10 | 3 |
| insufficient_evidence | 0 | 0 | 14 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.864 | 0.859 |
