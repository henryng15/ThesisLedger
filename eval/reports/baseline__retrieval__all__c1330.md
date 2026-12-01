# Eval report: `baseline` · retrieval · split=all

- Run: 2026-11-30 23:26 UTC · commit `7a692fc-dirty` · 150 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "baseline", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"type": "llm"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 150 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.173 [0.120, 0.227] |
| success@5 | 0.367 [0.293, 0.440] |
| success@10 | 0.553 [0.467, 0.633] |
| recall@5 | 0.151 [0.112, 0.189] |
| recall@10 | 0.298 [0.243, 0.351] |
| mrr | 0.260 [0.204, 0.316] |
| ndcg@10 | 0.207 [0.166, 0.246] |
| latency p50 / p95 | 1779 ms / 3156 ms |
