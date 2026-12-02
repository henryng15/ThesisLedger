#!/usr/bin/env bash
# Follow-up for exp/reranker-verifier, required by the amended selection rule once a
# configuration with the new verifier passed on dev: retrain the control (the original
# recipe, same seed, no 10-Q pairs) WITH an ONNX export, so the pipeline can be run with
# it and the 10-Q data separated from retraining noise. Its pair scores are written again,
# to compare with the first control run.
set -euo pipefail
mkdir -p ml/artifacts
TENQ=ml/data/verifier_10q
echo "== smoke"
python -u ml/verifier/train.py --smoke --score-sets $TENQ/eval_dev.jsonl --no-base-export --no-int8 \
    --out ml/artifacts/verifier_control_export
echo "== control with export"
python -u ml/verifier/train.py --score-sets $TENQ/pairdev.jsonl ml/data/verifier/dev.jsonl $TENQ/eval_dev.jsonl \
    --no-base-export --no-int8 --out ml/artifacts/verifier_control_export
rm -rf ml/artifacts/verifier_control_export_smoke ml/artifacts/verifier_control_export/checkpoints
echo "== done"
