"""CPU latency and memory of an ONNX reranker on real candidate pools.

For the first N dev claims, scores each claim's pool-30 union (what production
would rerank) with onnxruntime on CPU, as the app would, and reports per-claim
p50/p95 and peak RSS. It also checks the ONNX scores against the GPU scores
from ml/reranker/score.py (top-5 overlap and rank correlation), so the model
being timed is the model that was evaluated.

    python eval/analysis/rerank_latency.py ml/artifacts/reranker/onnx/bge-base ml/artifacts/reranker/scores_bge-base.jsonl --claims 10
"""
import argparse, json, os, resource, statistics, time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument("model_dir", type=Path)
parser.add_argument("gpu_scores", type=Path)
parser.add_argument("--claims", type=int, default=10)
parser.add_argument("--threads", type=int, default=4)
parser.add_argument("--batch", type=int, default=16)
parser.add_argument("--max-length", type=int, default=512)
args = parser.parse_args()

import onnxruntime as ort
from tokenizers import Tokenizer

tok = Tokenizer.from_file(str(args.model_dir / "tokenizer.json"))
tok.enable_truncation(max_length=args.max_length, strategy="only_second")
tok.enable_padding()
opts = ort.SessionOptions(); opts.intra_op_num_threads = args.threads
t0 = time.perf_counter()
sess = ort.InferenceSession(str(args.model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])
load_s = time.perf_counter() - t0
inputs = {i.name for i in sess.get_inputs()}

gpu = {json.loads(l)["claim_id"]: json.loads(l)["scores"] for l in open(args.gpu_scores)}
pools = [json.loads(l) for l in open(ROOT / "ml/data/reranker/pools.jsonl")]
pools = [p for p in pools if p["split"] == "dev"][: args.claims]

times, overlaps, corrs, sizes = [], [], [], []
for p in pools:
    cands = [c for c in p["candidates"] if c["in_pool30"]]
    texts = [" ".join(c["text"].split()) for c in cands]
    started = time.perf_counter()
    scores = []
    for i in range(0, len(texts), args.batch):
        enc = tok.encode_batch([(p["claim"], t) for t in texts[i:i + args.batch]])
        feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
        if "token_type_ids" in inputs:
            feed["token_type_ids"] = np.zeros_like(feed["input_ids"])
        scores.extend(sess.run(None, feed)[0].reshape(-1).tolist())
    times.append(time.perf_counter() - started); sizes.append(len(cands))
    ref = [gpu[p["claim_id"]][c["chunk_id"]] for c in cands]
    top = lambda s: set(np.argsort(-np.array(s))[:5].tolist())
    overlaps.append(len(top(scores) & top(ref)) / 5)
    ra, rb = np.argsort(np.argsort(scores)), np.argsort(np.argsort(ref))
    corrs.append(float(np.corrcoef(ra, rb)[0, 1]))

rss_gb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
print(f"{args.model_dir.name}: load {load_s:.1f}s, {len(pools)} dev claims, candidates/claim median {statistics.median(sizes)}")
print(f"  per claim p50 {statistics.median(times):.1f}s p95 {np.percentile(times, 95):.1f}s "
      f"({1000 * sum(times) / sum(sizes):.0f} ms/pair, {args.threads} threads); peak RSS {rss_gb:.2f} GB")
print(f"  vs GPU scores: top-5 overlap {statistics.mean(overlaps):.2f}, rank correlation {statistics.mean(corrs):.3f}")
