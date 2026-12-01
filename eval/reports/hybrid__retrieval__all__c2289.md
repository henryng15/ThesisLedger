# Eval report: `hybrid` · retrieval · split=all

- Run: 2026-12-01 04:17 UTC · commit `049af51-dirty` · 150 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 150 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.127 [0.073, 0.187] |
| success@5 | 0.420 [0.347, 0.493] |
| success@10 | 0.587 [0.500, 0.667] |
| recall@5 | 0.169 [0.131, 0.206] |
| recall@10 | 0.288 [0.237, 0.338] |
| mrr | 0.255 [0.202, 0.308] |
| ndcg@10 | 0.206 [0.166, 0.242] |
| latency p50 / p95 | 1495 ms / 2027 ms |
