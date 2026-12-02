# Eval report: `rerank_bge-v2-m3` · verify · split=test

- Run: 2026-12-02 05:30 UTC · commit `9aff422-dirty` · 100 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "rerank_bge-v2-m3", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": "ml/artifacts/reranker/scores_bge-v2-m3.jsonl"}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.650 [0.550, 0.750] |
| macro-F1 | 0.653 [0.553, 0.741] |
| cited chunk holds gold evidence | 0.824 (of 51 judged) |
| quote contains gold patterns | 0.824 (of 51 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.8 s / 5.5 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.893 | 0.714 | 0.794 | 35 |
| contradicted | 0.548 | 0.657 | 0.597 | 35 |
| insufficient_evidence | 0.567 | 0.567 | 0.567 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 25 | 6 | 4 |
| contradicted | 3 | 23 | 9 |
| insufficient_evidence | 0 | 13 | 17 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.733 | 0.683 |
| xbrl | 85 | 0.635 | 0.632 |
