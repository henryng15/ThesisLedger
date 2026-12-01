# Eval report: `baseline` · e2e · split=test

- Run: 2026-11-30 23:43 UTC · commit `a86ddb0-dirty` · 100 claims
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "baseline", "retriever": {"k": 5, "max_k": 10, "strategy": "dense"}, "verifier": {"type": "llm"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.340 [0.260, 0.440] |
| macro-F1 | 0.227 [0.162, 0.303] |
| latency per claim p50 / p95 | 2.1 s / 9.0 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 1.000 | 0.114 | 0.205 | 35 |
| contradicted | 0.000 | 0.000 | 0.000 | 35 |
| insufficient_evidence | 0.312 | 1.000 | 0.476 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 4 | 0 | 31 |
| contradicted | 0 | 0 | 35 |
| insufficient_evidence | 0 | 0 | 30 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.600 | 0.505 |
| xbrl | 85 | 0.294 | 0.152 |
