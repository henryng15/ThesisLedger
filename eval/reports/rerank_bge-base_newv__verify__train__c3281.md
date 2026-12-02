# Eval report: `rerank_bge-base_newv` · verify · split=train

- Run: 2026-12-02 14:27 UTC · commit `6cc904f` · 90 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 90 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.767 [0.678, 0.856] |
| macro-F1 | 0.773 [0.685, 0.857] |
| cited chunk holds gold evidence | 0.707 (of 41 judged) |
| quote contains gold patterns | 0.707 (of 41 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.7 s / 5.1 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 1.000 | 0.633 | 0.776 | 30 |
| contradicted | 0.917 | 0.733 | 0.815 | 30 |
| insufficient_evidence | 0.596 | 0.933 | 0.727 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 19 | 0 | 11 |
| contradicted | 0 | 22 | 8 |
| insufficient_evidence | 0 | 2 | 28 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 90 | 0.767 | 0.773 |
