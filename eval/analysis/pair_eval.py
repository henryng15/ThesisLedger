"""Pair-level comparison of verifiers on identical (claim, passage) pairs.

score: run an ONNX verifier (CPU, onnxruntime, no torch) over pair files and
       write probabilities in the format train.py --score-sets writes.
report: compare score files group by group - filing form (10-K / 10-Q), pair
       kind, and whether the claim states a period - with accuracy, macro-F1 and
       per-label recall, plus how many pairs each model gets right that the other
       gets wrong.

    python eval/analysis/pair_eval.py score ml/artifacts/verifier/finetuned OUTDIR ml/data/verifier_10q/eval_dev.jsonl ...
    python eval/analysis/pair_eval.py report ml/data/verifier_10q/eval_dev.jsonl old=DIR1 new=DIR2 control=DIR3
"""
import json, os, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LABELS = ("entailment", "neutral", "contradiction")
PERIOD = re.compile(r"fiscal year \d{4}|months ended|as of [A-Z][a-z]+ \d{1,2}, \d{4}|from [A-Z][a-z]+ \d", re.I)


def read(path):
    return [json.loads(l) for l in open(path) if l.strip()]


def score(model_dir, out_dir, paths):
    sys.path[:0] = [ROOT, ROOT + '/backend']
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django; django.setup()
    from apps.rag.verifier import NLIVerifier
    from django.conf import settings
    v = NLIVerifier(Path(model_dir), "model.onnx", settings.VERIFIER_MAX_LEN)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    for path in paths:
        rows = read(path)
        with open(Path(out_dir) / Path(path).name, "w") as f:
            for r in rows:
                p = v.probabilities([r["premise"]], r["hypothesis"])[0]
                f.write(json.dumps({"claim_id": r.get("claim_id"), "hypothesis": r["hypothesis"], "label": r["label"],
                                    "probs": [round(float(x), 5) for x in p]}) + "\n")
        print(f"scored {len(rows)} pairs from {Path(path).name}", flush=True)


def f1s(gold, pred):
    out = {}
    for c in LABELS:
        tp = sum(g == c and p == c for g, p in zip(gold, pred)); fp = sum(g != c and p == c for g, p in zip(gold, pred))
        fn = sum(g == c and p != c for g, p in zip(gold, pred))
        pr = tp / (tp + fp) if tp + fp else 0; rc = tp / (tp + fn) if tp + fn else 0
        out[c] = (2 * pr * rc / (pr + rc) if pr + rc else 0, rc, tp + fn)
    return out


def report(pair_path, models):
    pairs = read(pair_path)
    preds = {}
    for name, d in models:
        rows = read(Path(d) / Path(pair_path).name)
        assert len(rows) == len(pairs) and all(a["hypothesis"] == b["hypothesis"] for a, b in zip(rows, pairs)), name
        preds[name] = [LABELS[max(range(3), key=lambda i: r["probs"][i])] for r in rows]
    groups = defaultdict(list)
    for i, p in enumerate(pairs):
        groups["all"].append(i)
        groups[f"form={p.get('form', '10-K')}"].append(i)
        groups[f"kind={p.get('form', '10-K')}:{p['kind']}"].append(i)
        groups["claim states a period" if PERIOD.search(p["hypothesis"]) else "claim states no period"].append(i)
    names = [n for n, _ in models]
    print(f"## {Path(pair_path).name}: {len(pairs)} pairs")
    print(f"  {'group':<38} {'n':>4} " + " ".join(f"{n + ' acc/mF1':>16}" for n in names))
    for g in sorted(groups, key=lambda g: (g != 'all', g)):
        idx = groups[g]; gold = [pairs[i]["label"] for i in idx]
        cells = []
        for n in names:
            pr = [preds[n][i] for i in idx]
            acc = sum(a == b for a, b in zip(gold, pr)) / len(idx)
            present = [c for c in LABELS if c in gold]
            f = f1s(gold, pr)
            mf1 = sum(f[c][0] for c in present) / len(present)
            cells.append(f"{acc:.3f}/{mf1:.3f}")
        print(f"  {g:<38} {len(idx):>4} " + " ".join(f"{c:>16}" for c in cells))
    if len(names) >= 2:
        a, b = names[0], names[-1]
        gold = [p["label"] for p in pairs]
        fixed = sum(preds[a][i] != gold[i] and preds[b][i] == gold[i] for i in range(len(pairs)))
        broken = sum(preds[a][i] == gold[i] and preds[b][i] != gold[i] for i in range(len(pairs)))
        print(f"  pairs {a} wrong -> {b} right: {fixed}; {a} right -> {b} wrong: {broken}")
        for n in names:
            f = f1s(gold, preds[n])
            print(f"  {n:<8} recall " + " ".join(f"{c[:4]} {f[c][1]:.3f}" for c in LABELS))


if __name__ == "__main__":
    if sys.argv[1] == "score":
        score(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        report(sys.argv[2], [tuple(a.split("=", 1)) for a in sys.argv[3:]])
