# Eval report: `hybrid` · retrieval · split=all

- Run: 2026-12-01 03:11 UTC · commit `019227e-dirty` · 150 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 150 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.180 [0.120, 0.240] |
| success@5 | 0.573 [0.493, 0.653] |
| success@10 | 0.680 [0.607, 0.753] |
| recall@5 | 0.276 [0.228, 0.326] |
| recall@10 | 0.398 [0.339, 0.459] |
| mrr | 0.324 [0.266, 0.381] |
| ndcg@10 | 0.283 [0.236, 0.326] |
| latency p50 / p95 | 1371 ms / 1668 ms |
