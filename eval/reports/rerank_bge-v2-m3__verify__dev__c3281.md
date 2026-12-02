# Eval report: `rerank_bge-v2-m3` · verify · split=dev

- Run: 2026-12-02 07:57 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-v2-m3", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-v2-m3.jsonl", "ml/artifacts/reranker/scores_bge-v2-m3_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.659 [0.523, 0.795] |
| macro-F1 | 0.665 [0.512, 0.795] |
| cited chunk holds gold evidence | 0.500 (of 30 judged) |
| quote contains gold patterns | 0.500 (of 30 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 6.2 s / 8.6 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.733 | 0.733 | 0.733 | 15 |
| contradicted | 0.500 | 0.733 | 0.595 | 15 |
| insufficient_evidence | 1.000 | 0.500 | 0.667 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 11 | 4 | 0 |
| contradicted | 4 | 11 | 0 |
| insufficient_evidence | 0 | 7 | 7 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.659 | 0.665 |
