# Eval report: `hybrid_t216` · verify · split=test

- Run: 2026-12-02 04:30 UTC · commit `9aff422-dirty` · 100 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid_t216", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "display_temperature": 2.16, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 100 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.610 [0.520, 0.710] |
| macro-F1 | 0.615 [0.521, 0.708] |
| cited chunk holds gold evidence | 0.711 (of 45 judged) |
| quote contains gold patterns | 0.711 (of 45 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 4.7 s / 6.4 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.870 | 0.571 | 0.690 | 35 |
| contradicted | 0.553 | 0.600 | 0.575 | 35 |
| insufficient_evidence | 0.513 | 0.667 | 0.580 | 30 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 20 | 7 | 8 |
| contradicted | 3 | 21 | 11 |
| insufficient_evidence | 0 | 10 | 20 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| human | 15 | 0.733 | 0.725 |
| xbrl | 85 | 0.588 | 0.591 |
