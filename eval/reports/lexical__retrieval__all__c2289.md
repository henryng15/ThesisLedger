# Eval report: `lexical` · retrieval · split=all

- Run: 2026-12-01 04:14 UTC · commit `049af51-dirty` · 150 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "lexical", "retriever": {"k": 5, "max_k": 10, "strategy": "lexical"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 150 claims with gold evidence (0 unretrievable: evidence split across chunks; 0 errors).

| Metric | Value [95% CI] |
|---|---|
| success@1 | 0.153 [0.100, 0.213] |
| success@5 | 0.440 [0.367, 0.520] |
| success@10 | 0.587 [0.507, 0.667] |
| recall@5 | 0.189 [0.149, 0.234] |
| recall@10 | 0.303 [0.250, 0.357] |
| mrr | 0.274 [0.221, 0.331] |
| ndcg@10 | 0.216 [0.177, 0.254] |
| latency p50 / p95 | 180 ms / 203 ms |
