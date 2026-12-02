#!/usr/bin/env python3
"""Export a cross-encoder reranker to ONNX (fp32) for CPU latency measurement.

Runs on a rented GPU box (AGENTS.md: no transformers on the dev machine). Checks
the ONNX logits against torch on a few pairs before declaring success.

    python ml/reranker/export_onnx.py --model BAAI/bge-reranker-v2-m3 --out ml/artifacts/reranker/onnx/bge-v2-m3
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForSequenceClassification.from_pretrained(args.model).float().cpu().eval()
    args.out.mkdir(parents=True, exist_ok=True)
    dummy = tok(["Revenue grew."], ["Total revenue was $10 billion in 2025."], return_tensors="pt")
    path = args.out / "model.onnx"
    torch.onnx.export(model, (dummy["input_ids"], dummy["attention_mask"]), str(path), dynamo=False,
                      input_names=["input_ids", "attention_mask"], output_names=["logits"],
                      dynamic_axes={"input_ids": {0: "batch", 1: "seq"}, "attention_mask": {0: "batch", 1: "seq"},
                                    "logits": {0: "batch"}}, opset_version=17)
    tok.save_pretrained(args.out)

    import onnxruntime as ort

    pairs = [("Apple's revenue increased in fiscal 2025.", "Total net sales $ 416,161 $ 391,035 " * 20),
             ("Exxon's cash fell.", "Cash and cash equivalents 10,681 23,029")]
    enc = tok([p for p, _ in pairs], [q for _, q in pairs], truncation=True, max_length=512, padding=True,
              return_tensors="pt")
    with torch.no_grad():
        ref = model(**enc).logits.numpy()
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    got = sess.run(["logits"], {"input_ids": enc["input_ids"].numpy(), "attention_mask": enc["attention_mask"].numpy()})[0]
    diff = float(np.abs(ref - got).max())
    print(f"exported {args.model} -> {path} ({path.stat().st_size / 1e6:.0f} MB, plus external data if any); "
          f"max |torch - onnx| = {diff:.2e}", flush=True)
    if diff > 1e-3:
        raise SystemExit("ONNX output does not match torch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
