# Eval report: `rerank_bge-v2-m3_newv` · verify · split=dev

- Run: 2026-12-02 08:07 UTC · commit `6cc904f` · 44 claims
- Corpus: 21 filings, 3281 chunks
- Config: `{"datasets": ["xbrl_claims.jsonl", "holdout_claims.jsonl"], "include_human": true, "name": "rerank_bge-v2-m3_newv", "retriever": {"k": 5, "max_k": 10, "pool": 30, "rerank": {"pool": 30, "scores": ["ml/artifacts/reranker/scores_bge-v2-m3.jsonl", "ml/artifacts/reranker/scores_bge-v2-m3_holdout.jsonl"]}, "strategy": "hybrid_rrf"}, "verifier": {"contradict_threshold": 0.5, "entail_threshold": 0.5, "model_dir": "ml/artifacts/verifier_new/finetuned", "onnx_file": "model.onnx", "type": "nli"}}`
- Intervals are 95% percentile bootstrap (1,000 resamples).

Scored 44 claims (0 errors).

| Metric | Value [95% CI] |
|---|---|
| accuracy | 0.841 [0.727, 0.932] |
| macro-F1 | 0.841 [0.721, 0.937] |
| cited chunk holds gold evidence | 0.586 (of 29 judged) |
| quote contains gold patterns | 0.586 (of 29 judged; pattern match, not proof) |
| latency per claim p50 / p95 | 5.9 s / 9.3 s |

| Verdict | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| supported | 0.800 | 0.800 | 0.800 | 15 |
| contradicted | 0.786 | 0.733 | 0.759 | 15 |
| insufficient_evidence | 0.933 | 1.000 | 0.966 | 14 |

Confusion (rows = gold, columns = predicted):

| gold \ pred | supported | contradicted | insufficient_evidence |
|---|---|---|---|
| supported | 12 | 3 | 0 |
| contradicted | 3 | 11 | 1 |
| insufficient_evidence | 0 | 0 | 14 |

| Source | n | accuracy | macro-F1 |
|---|---|---|---|
| xbrl | 44 | 0.841 | 0.841 |
