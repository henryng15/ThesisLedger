# Eval report: `hybrid_t216` · verify · split=dev

- Run: 2026-12-02 04:22 UTC · commit `9aff422-dirty` · 44 claims
- Corpus: 15 filings, 2289 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl"], "include_human": true, "name": "hybrid_t216", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "display_temperature": 2.16, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.614 [0.477, 0.750] |
| macro-F1 | 0.618 [0.460, 0.746] |
| cited chunk holds gold evidence | 0.286 (of 28 judged) |
| quote contains gold patterns | 0.286 (of 28 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 5.4 s / 6.8 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.611 | 0.733 | 0.667 | 15 |
| contradicted | 0.467 | 0.467 | 0.467 | 15 |
| insufficient_evidence | 0.818 | 0.643 | 0.720 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 11 | 3 | 1 |
| contradicted | 7 | 7 | 1 |
| insufficient_evidence | 0 | 5 | 9 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.614 | 0.618 |
