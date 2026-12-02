# Eval report: `rerank_bge-base_ctrl` · verify · split=dev

- Run: 2026-12-02 14:47 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-base_ctrl", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-base.jsonl", "ml/artifacts/reranker/scores_bge-base_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_control_export/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.705 [0.568, 0.841] |
| macro-F1 | 0.708 [0.562, 0.831] |
| cited chunk holds gold evidence | 0.433 (of 30 judged) |
| quote contains gold patterns | 0.433 (of 30 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.6 s / 5.1 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.706 | 0.800 | 0.750 | 15 |
| contradicted | 0.579 | 0.733 | 0.647 | 15 |
| insufficient_evidence | 1.000 | 0.571 | 0.727 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 12 | 3 | 0 |
| contradicted | 4 | 11 | 0 |
| insufficient_evidence | 1 | 5 | 8 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.705 | 0.708 |
