# Eval report: `baseline` · retrieval · split=test

- Run: 2026-11-30 23:28 UTC · commit `7a692fc-dirty` · 60 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "baseline", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"type": "llm"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 60 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.267 [0.150, 0.383] |
| success@5 | 0.533 [0.400, 0.667] |
| success@10 | 0.667 [0.550, 0.783] |
| recall@5 | 0.259 [0.178, 0.349] |
| recall@10 | 0.428 [0.335, 0.524] |
| mrr | 0.373 [0.271, 0.490] |
| ndcg@10 | 0.316 [0.237, 0.400] |
| latency p50 / p95 | 1622 ms / 2579 ms |
