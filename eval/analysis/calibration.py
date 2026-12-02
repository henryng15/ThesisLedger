"""Passage-level calibration of the verifier on ml/data/verifier/dev.jsonl (10-K pairs, 4 companies).

Scores every pair with the ONNX model (CPU), fits one temperature on PEP+CAT by NLL,
reports accuracy, NLL and ECE (15 bins, top label) on XOM+ORCL before and after.
Logits are cached so the fit can be redone without rescoring.
"""
import json, os, sys
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, ROOT + '/backend']
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django; django.setup()
from django.conf import settings
from pathlib import Path
from apps.rag.verifier import NLIVerifier, LABELS, normalize

CACHE = Path(sys.argv[1])
rows = [json.loads(l) for l in open(f'{ROOT}/ml/data/verifier/dev.jsonl')]
if CACHE.exists():
    logits = np.load(CACHE)
else:
    v = NLIVerifier(Path(settings.VERIFIER_MODEL_DIR), settings.VERIFIER_ONNX_FILE, settings.VERIFIER_MAX_LEN)
    out = []
    for i in range(0, len(rows), 8):
        batch = rows[i:i + 8]
        encs = v.tokenizer.encode_batch([(normalize(r['premise']), r['hypothesis']) for r in batch])
        ids = np.array([e.ids for e in encs], dtype=np.int64); mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        out.append(v.session.run(['logits'], {'input_ids': ids, 'attention_mask': mask})[0][:, v.order])
        if i % 200 == 0: print(i, flush=True)
    logits = np.concatenate(out); np.save(CACHE, logits)

y = np.array([LABELS.index(r['label']) for r in rows])
fit = np.array([r['ticker'] in ('PEP', 'CAT') for r in rows])


def softmax(z, t):
    z = z / t; z = z - z.max(1, keepdims=True); e = np.exp(z); return e / e.sum(1, keepdims=True)


def nll(p, y): return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1)).mean())


def ece(p, y, bins=15):
    conf, pred = p.max(1), p.argmax(1); edges = np.linspace(0, 1, bins + 1); total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any(): total += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(total)


ts = np.exp(np.linspace(np.log(0.25), np.log(10), 400))
t_best = ts[int(np.argmin([nll(softmax(logits[fit], t), y[fit]) for t in ts]))]
for name, m in (('fit PEP+CAT', fit), ('held-out XOM+ORCL', ~fit)):
    for t in (1.0, t_best):
        p = softmax(logits[m], t)
        print(f'{name:<18} T={t:5.2f} n={m.sum()} acc={(p.argmax(1) == y[m]).mean():.3f} '
              f'NLL={nll(p, y[m]):.3f} ECE={ece(p, y[m]):.3f} mean conf={p.max(1).mean():.3f}')
p = softmax(logits[~fit], 1.0)
conf, ok = p.max(1), p.argmax(1) == y[~fit]
print('held-out reliability at T=1 (conf bin: n, accuracy):')
for lo, hi in ((0, .6), (.6, .8), (.8, .9), (.9, .99), (.99, 1.01)):
    m = (conf >= lo) & (conf < hi)
    if m.any(): print(f'  [{lo:.2f},{min(hi,1):.2f}) n={m.sum():>4} acc={ok[m].mean():.3f}')
