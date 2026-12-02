# Eval report: `hybrid_ctrl` · verify · split=dev

- Run: 2026-12-02 14:44 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "hybrid_ctrl", "retriever": {"k": 5, "max_k": 10, "pool": 30, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_control_export/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.682 [0.545, 0.818] |
| macro-F1 | 0.687 [0.534, 0.807] |
| cited chunk holds gold evidence | 0.286 (of 28 judged) |
| quote contains gold patterns | 0.286 (of 28 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 3.7 s / 5.3 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.688 | 0.733 | 0.710 | 15 |
| contradicted | 0.562 | 0.600 | 0.581 | 15 |
| insufficient_evidence | 0.833 | 0.714 | 0.769 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 11 | 3 | 1 |
| contradicted | 5 | 9 | 1 |
| insufficient_evidence | 0 | 4 | 10 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.682 | 0.687 |
