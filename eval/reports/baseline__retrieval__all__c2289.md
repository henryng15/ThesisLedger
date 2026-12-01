# Eval report: `baseline` · retrieval · split=all

- Run: 2026-12-01 04:13 UTC · commit `049af51-dirty` · 150 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "baseline", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"type": "llm"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 150 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.147 [0.093, 0.207] |
| success@5 | 0.333 [0.260, 0.407] |
| success@10 | 0.393 [0.313, 0.467] |
| recall@5 | 0.116 [0.086, 0.147] |
| recall@10 | 0.151 [0.114, 0.184] |
| mrr | 0.216 [0.160, 0.272] |
| ndcg@10 | 0.133 [0.099, 0.166] |
| latency p50 / p95 | 1215 ms / 1815 ms |
