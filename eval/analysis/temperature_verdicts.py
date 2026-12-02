"""Claim-level effect of temperature scaling, rebuilt from logged per-passage probabilities.

p_T is proportional to p ** (1 / T), which is softmax(logits / T) up to the 4-decimal
rounding of the logged probabilities (zeros are clipped to 1e-5). Thresholds stay at 0.5/0.5.

    python eval/analysis/temperature_verdicts.py 2.16 dev train
"""
import json, os, sys
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from eval.analyze import claims_by_id
from eval.metrics import classification_scores
from eval.tune_thresholds import predict

T = float(sys.argv[1]); cl = claims_by_id()
for split in sys.argv[2:]:
    rows = json.load(open(f'{ROOT}/eval/reports/hybrid__verify__{split}__c2289.json'))['rows']
    gold = [cl[r['claim_id']].label for r in rows]
    for t in (1.0, T):
        pred, confs, oks = [], [], []
        for r, g in zip(rows, gold):
            p = np.array([[x['p_entail'], x['p_neutral'], x['p_contradict']] for x in r['passages']])
            q = np.clip(p, 1e-5, 1) ** (1 / t); q /= q.sum(1, keepdims=True)
            v = predict(q[:, 0].max(), q[:, 2].max(), 0.5, 0.5); pred.append(v)
            if v != 'insufficient_evidence':
                confs.append(max(q[:, 0].max(), q[:, 2].max())); oks.append(v == g)
        s = classification_scores(gold, pred)
        hi = [ok for c, ok in zip(confs, oks) if c >= 0.9]
        print(f'{split} T={t:.2f}: macro-F1 {s["macro_f1"]:.3f} acc {s["accuracy"]:.3f} committed {len(confs)}/{len(rows)} '
              f'mean conf {np.mean(confs):.3f} vs precision {np.mean(oks):.3f}; conf>=0.9: {len(hi)} at precision {np.mean(hi) if hi else float("nan"):.3f}')
