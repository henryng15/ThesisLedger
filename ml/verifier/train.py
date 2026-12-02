#!/usr/bin/env python3
"""Fine-tune a DeBERTa-v3 NLI checkpoint as the claim verifier; export to ONNX.

Runs on a GPU box (see scripts/runpod_job.py) and reads
ml/data/verifier/{train,dev}.jsonl from build_data.py.

1. Score the base checkpoint zero-shot on dev: the baseline to beat.
2. Fine-tune on the domain pairs plus a VitaminC sample. VitaminC pairs differ
   by one edited detail (often a number), which is the contradicted case the
   LLM baseline never got right.
3. Keep the epoch with the best dev macro-F1.
4. Export base and fine-tuned models to ONNX, quantize to int8, and score the
   int8 graphs on dev so the cost of quantization is measured, not assumed.

Outputs ml/artifacts/verifier/{base,finetuned}/{model.onnx,model_int8.onnx,tokenizer.json,...}
and ml/artifacts/verifier/metrics.json.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import time
from pathlib import Path

import numpy as np
import torch
from datasets import Dataset, load_dataset
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    DataCollatorWithPadding,
    Trainer,
    TrainingArguments,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "ml" / "data" / "verifier"
LABELS = ("entailment", "neutral", "contradiction")
VITAMINC_LABEL = {"SUPPORTS": "entailment", "REFUTES": "contradiction", "NOT ENOUGH INFO": "neutral"}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def macro_f1(gold: np.ndarray, pred: np.ndarray, n: int = 3) -> float:
    f1s = []
    for c in range(n):
        tp = int(((pred == c) & (gold == c)).sum())
        fp = int(((pred == c) & (gold != c)).sum())
        fn = int(((pred != c) & (gold == c)).sum())
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * p * r / (p + r) if p + r else 0.0)
    return float(np.mean(f1s))


def to_dataset(rows: list[dict], tokenizer, label2id: dict, max_len: int) -> Dataset:
    ds = Dataset.from_dict({
        "premise": [r["premise"] for r in rows],
        "hypothesis": [r["hypothesis"] for r in rows],
        "label": [label2id[r["label"]] for r in rows],
    })
    # Premise first, as in NLI pre-training; truncate the passage, never the claim.
    return ds.map(lambda b: tokenizer(b["premise"], b["hypothesis"], truncation="only_first",
                                      max_length=max_len), batched=True,
                  remove_columns=["premise", "hypothesis"])


def vitaminc_sample(n: int, seed: int) -> list[dict]:
    """n random VitaminC training pairs.

    Falls back to reading the raw file from the Hub when the installed
    `datasets` cannot load the repo (newer releases dropped loading scripts).
    """
    if n <= 0:
        return []
    try:
        rows = list(load_dataset("tals/vitaminc", split="train"))
    except Exception as e:  # noqa: BLE001
        print(f"load_dataset failed ({type(e).__name__}: {e}); reading the raw file", flush=True)
        from huggingface_hub import hf_hub_download

        path = hf_hub_download("tals/vitaminc", "train.jsonl", repo_type="dataset")
        rows = read_jsonl(Path(path))
    rows = random.Random(seed).sample(rows, min(n, len(rows)))
    return [{"premise": r["evidence"], "hypothesis": r["claim"], "label": VITAMINC_LABEL[r["label"]]}
            for r in rows]


def score_pairs(model, tokenizer, label2id: dict, paths: list[Path], out_dir: Path, max_len: int,
                limit: int | None = None) -> None:
    """Write (P(entailment), P(neutral), P(contradiction)) for every pair in each file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    device = next(model.parameters()).device
    model.eval()
    order = [label2id[label] for label in LABELS]
    for path in paths:
        rows = read_jsonl(path)[:limit]
        with (out_dir / path.name).open("w") as f, torch.no_grad():
            for i in range(0, len(rows), 32):
                batch = rows[i:i + 32]
                enc = tokenizer([" ".join(r["premise"].split()) for r in batch], [r["hypothesis"] for r in batch],
                                truncation="only_first", max_length=max_len, padding=True, return_tensors="pt").to(device)
                probs = torch.softmax(model(**enc).logits.float(), dim=-1)[:, order].cpu().tolist()
                for r, p in zip(batch, probs):
                    f.write(json.dumps({"claim_id": r.get("claim_id"), "hypothesis": r["hypothesis"],
                                        "label": r["label"], "probs": [round(x, 5) for x in p]}) + "\n")
        print(f"scored {len(rows)} pairs from {path.name}", flush=True)


def export_onnx(model, tokenizer, out_dir: Path, int8: bool = True) -> Path:
    """TorchScript exporter first (stable for DeBERTa), dynamo as a fallback."""
    out_dir.mkdir(parents=True, exist_ok=True)
    model = model.float().cpu().eval()
    dummy = tokenizer("A passage.", "A claim.", return_tensors="pt")
    args = (dummy["input_ids"], dummy["attention_mask"])
    path = out_dir / "model.onnx"
    kwargs = dict(input_names=["input_ids", "attention_mask"], output_names=["logits"],
                  dynamic_axes={"input_ids": {0: "batch", 1: "seq"}, "attention_mask": {0: "batch", 1: "seq"},
                                "logits": {0: "batch"}}, opset_version=17)
    try:
        torch.onnx.export(model, args, str(path), dynamo=False, **kwargs)
    except Exception as e:  # noqa: BLE001
        print(f"TorchScript export failed ({e}); trying dynamo")
        torch.onnx.export(model, args, str(path), dynamo=True, **kwargs)
    tokenizer.save_pretrained(out_dir)
    model.config.save_pretrained(out_dir)
    if int8:
        from onnxruntime.quantization import QuantType, quantize_dynamic

        quantize_dynamic(str(path), str(out_dir / "model_int8.onnx"), weight_type=QuantType.QInt8)
    return path


def onnx_dev_scores(onnx_path: Path, tokenizer, rows: list[dict], label2id: dict, max_len: int) -> dict:
    import onnxruntime as ort

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    preds, started = [], time.perf_counter()
    for i in range(0, len(rows), 16):
        batch = rows[i:i + 16]
        enc = tokenizer([r["premise"] for r in batch], [r["hypothesis"] for r in batch],
                        truncation="only_first", max_length=max_len, padding=True, return_tensors="np")
        logits = session.run(["logits"], {"input_ids": enc["input_ids"].astype(np.int64),
                                          "attention_mask": enc["attention_mask"].astype(np.int64)})[0]
        preds.extend(logits.argmax(-1).tolist())
    gold = np.array([label2id[r["label"]] for r in rows])
    pred = np.array(preds)
    return {"accuracy": float((gold == pred).mean()), "macro_f1": macro_f1(gold, pred),
            "ms_per_pair_cpu": 1000 * (time.perf_counter() - started) / len(rows)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli")
    parser.add_argument("--vitaminc", type=int, default=20000, help="VitaminC pairs mixed in")
    parser.add_argument("--domain-upsample", type=int, default=2)
    parser.add_argument("--epochs", type=float, default=2)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-len", type=int, default=512)
    parser.add_argument("--onnx-dev-limit", type=int, default=400, help="dev pairs scored per ONNX graph on CPU")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=ROOT / "ml" / "artifacts" / "verifier")
    parser.add_argument("--extra-train", type=Path, nargs="*", default=[],
                        help="more domain pairs (e.g. ml/data/verifier_10q/train.jsonl), mixed in --extra-upsample times")
    parser.add_argument("--extra-upsample", type=int, default=1)
    parser.add_argument("--score-sets", type=Path, nargs="*", default=[],
                        help="pair files to score with the fine-tuned model; probabilities go to <out>/pair_scores/")
    parser.add_argument("--no-base-export", action="store_true", help="skip exporting the base checkpoint")
    parser.add_argument("--no-int8", action="store_true", help="skip int8 quantization (it collapses DeBERTa-v3)")
    parser.add_argument("--no-export", action="store_true", help="skip ONNX export entirely (control runs)")
    parser.add_argument("--smoke", action="store_true",
                        help="run every step on a few dozen examples, to catch errors before a long run")
    args = parser.parse_args()
    if args.smoke:
        args.vitaminc, args.epochs, args.onnx_dev_limit = 64, 1, 16
        args.out = args.out.parent / (args.out.name + "_smoke")

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    print(f"torch {torch.__version__}, cuda {torch.cuda.is_available()}, "
          f"gpu {torch.cuda.get_device_name(0) if torch.cuda.is_available() else '-'}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.base)
    model = AutoModelForSequenceClassification.from_pretrained(args.base)
    label2id = {k.lower(): v for k, v in model.config.label2id.items()}
    assert set(label2id) == set(LABELS), f"unexpected labels {label2id}"

    train_rows = read_jsonl(DATA / "train.jsonl")
    dev_rows = read_jsonl(DATA / "dev.jsonl")
    if args.smoke:
        train_rows, dev_rows = train_rows[:64], dev_rows[:32]
    extra_rows = [r for path in args.extra_train for r in read_jsonl(path)]
    if args.smoke:
        extra_rows = extra_rows[:32]
    # VitaminC is sampled first and from its own generator, so a run with and a
    # run without --extra-train see the same VitaminC pairs.
    mix = train_rows * args.domain_upsample + vitaminc_sample(args.vitaminc, args.seed) \
        + extra_rows * args.extra_upsample
    random.shuffle(mix)
    print(f"train mix: {len(train_rows)} domain x{args.domain_upsample} + {args.vitaminc} VitaminC "
          f"+ {len(extra_rows)} extra x{args.extra_upsample} = {len(mix)}; dev {len(dev_rows)}", flush=True)

    train_ds = to_dataset(mix, tokenizer, label2id, args.max_len)
    dev_ds = to_dataset(dev_rows, tokenizer, label2id, args.max_len)

    def compute_metrics(p):
        pred = p.predictions.argmax(-1)
        return {"accuracy": float((pred == p.label_ids).mean()), "macro_f1": macro_f1(p.label_ids, pred)}

    bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    training_args = TrainingArguments(
        output_dir=str(args.out / "checkpoints"), num_train_epochs=args.epochs,
        learning_rate=args.lr, per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=32, warmup_ratio=0.06, weight_decay=0.01,
        eval_strategy="epoch", save_strategy="epoch", save_total_limit=1,
        load_best_model_at_end=True, metric_for_best_model="macro_f1",
        bf16=bf16, fp16=torch.cuda.is_available() and not bf16,
        logging_steps=100, report_to=[], seed=args.seed, dataloader_num_workers=2,
    )
    trainer = Trainer(model=model, args=training_args, train_dataset=train_ds, eval_dataset=dev_ds,
                      data_collator=DataCollatorWithPadding(tokenizer), compute_metrics=compute_metrics)

    metrics: dict = {"base": args.base, "args": {k: str(v) for k, v in vars(args).items()},
                     "data": {"domain_train": len(train_rows), "extra_train": len(extra_rows),
                              "dev": len(dev_rows), "mix": len(mix)}}
    metrics["zero_shot_dev"] = trainer.evaluate()
    print("zero-shot dev:", metrics["zero_shot_dev"], flush=True)

    started = time.time()
    trainer.train()
    metrics["train_minutes"] = (time.time() - started) / 60
    metrics["finetuned_dev"] = trainer.evaluate()
    metrics["log_history"] = trainer.state.log_history
    print("fine-tuned dev:", metrics["finetuned_dev"], flush=True)

    if args.score_sets:
        score_pairs(trainer.model, tokenizer, label2id, args.score_sets, args.out / "pair_scores", args.max_len,
                    limit=16 if args.smoke else None)

    sample = random.Random(args.seed).sample(dev_rows, min(args.onnx_dev_limit, len(dev_rows)))
    models = [] if args.no_export else [("finetuned", trainer.model)]
    if not args.no_export and not args.no_base_export:
        models.append(("base", AutoModelForSequenceClassification.from_pretrained(args.base)))
    graphs = ("model.onnx",) if args.no_int8 else ("model.onnx", "model_int8.onnx")
    for name, m in models:
        out_dir = args.out / name
        export_onnx(m, tokenizer, out_dir, int8=not args.no_int8)
        metrics[f"{name}_onnx"] = {
            graph: onnx_dev_scores(out_dir / graph, tokenizer, sample, label2id, args.max_len)
            for graph in graphs
        }
        print(name, "onnx dev:", metrics[f"{name}_onnx"], flush=True)

    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))

    # The best weights are already exported to ONNX; the Trainer checkpoints are
    # ~2 GB of optimizer state nobody fetches, and they slow every download.
    shutil.rmtree(args.out / "checkpoints", ignore_errors=True)
    print(f"wrote {args.out / 'metrics.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
