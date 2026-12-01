# Eval report: `lexical` · retrieval · split=all

- Run: 2026-12-01 03:08 UTC · commit `019227e-dirty` · 150 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "lexical", "retriever": {"k": 5, "max_k": 10, "strategy": "lexical"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 150 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.193 [0.133, 0.260] |
| success@5 | 0.487 [0.413, 0.567] |
| success@10 | 0.673 [0.593, 0.753] |
| recall@5 | 0.240 [0.192, 0.286] |
| recall@10 | 0.392 [0.334, 0.452] |
| mrr | 0.318 [0.259, 0.378] |
| ndcg@10 | 0.275 [0.231, 0.320] |
| latency p50 / p95 | 104 ms / 138 ms |
