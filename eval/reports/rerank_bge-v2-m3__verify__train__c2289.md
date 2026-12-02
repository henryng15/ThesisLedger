# Eval report: `rerank_bge-v2-m3` · verify · split=train

- Run: 2026-12-02 05:23 UTC · commit `9aff422-dirty` · 90 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "rerank_bge-v2-m3", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": "ml/artifacts/reranker/scores_bge-v2-m3.jsonl"}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 90 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.822 [0.744, 0.900] |
| macro-F1 | 0.823 [0.741, 0.901] |
| cited chunk holds gold evidence | 0.511 (of 45 judged) |
| quote contains gold patterns | 0.511 (of 45 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.6 s / 4.9 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 1.000 | 0.633 | 0.776 | 30 |
| contradicted | 0.962 | 0.833 | 0.893 | 30 |
| insufficient_evidence | 0.667 | 1.000 | 0.800 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 19 | 1 | 10 |
| contradicted | 0 | 25 | 5 |
| insufficient_evidence | 0 | 0 | 30 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 90 | 0.822 | 0.823 |
