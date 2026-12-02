#!/usr/bin/env bash
# One GPU job for exp/reranker-verifier (run through scripts/runpod_job.py, see
# eval/analysis/reranker_verifier.md). Smoke passes first, so an error surfaces in
# a minute; then:
#   1. rerank scores for the holdout candidate pools (bge-v2-m3, bge-base)
#   2. ONNX export of bge-v2-m3, checked against torch, for CPU latency
#   3. verifier "new":     the original recipe + 10-Q pairs, exported to ONNX
#   4. verifier "control": the original recipe alone, same seed, not exported
# Both verifiers score the same pair sets, so new vs control isolates the 10-Q data
# from run-to-run retraining noise.
set -euo pipefail
mkdir -p ml/artifacts

TENQ=ml/data/verifier_10q
SETS="$TENQ/pairdev.jsonl ml/data/verifier/dev.jsonl $TENQ/eval_dev.jsonl $TENQ/eval_test.jsonl $TENQ/eval_holdout.jsonl"
COMMON="--no-base-export --no-int8"

echo "== smoke"
python -u ml/verifier/train.py --smoke --extra-train $TENQ/train.jsonl --score-sets $TENQ/pairdev.jsonl $COMMON \
    --out ml/artifacts/verifier_new
python -u ml/reranker/score.py --smoke --pools ml/data/reranker/pools_holdout.jsonl --tag _holdout --models bge-v2-m3 bge-base

echo "== rerank holdout pools"
python -u ml/reranker/score.py --pools ml/data/reranker/pools_holdout.jsonl --tag _holdout --models bge-v2-m3 bge-base

echo "== export bge-v2-m3 to ONNX"
python -u ml/reranker/export_onnx.py --model BAAI/bge-reranker-v2-m3 --out ml/artifacts/reranker/onnx/bge-v2-m3

echo "== verifier new (10-K recipe + 10-Q pairs)"
python -u ml/verifier/train.py --extra-train $TENQ/train.jsonl --score-sets $SETS $COMMON --out ml/artifacts/verifier_new

echo "== verifier control (10-K recipe alone)"
python -u ml/verifier/train.py --score-sets $SETS --no-export --out ml/artifacts/verifier_control

rm -rf ml/artifacts/verifier_new_smoke ml/artifacts/verifier_new/checkpoints ml/artifacts/verifier_control/checkpoints
echo "== done"
