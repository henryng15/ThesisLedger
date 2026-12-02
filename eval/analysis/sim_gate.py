"""Offline: apply the period gate (eval/analysis/periods.py) to logged passage scores.

Variant A only removes passages, so the verdict can be recomputed exactly from the
logged scores; the script asserts that the ungated recomputation matches the report.

    python eval/analysis/sim_gate.py dev train [--show]
"""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, ROOT + '/backend', os.path.dirname(__file__)]
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django; django.setup()
from apps.ledger.models import Chunk
from eval.analyze import claims_by_id
from eval.metrics import classification_scores
from periods import mismatch, claim_is_annual

T_E = T_C = 0.5
claims = claims_by_id()
show = '--show' in sys.argv


def verdict(ps):
    if not ps:
        return 'insufficient_evidence'
    e = max(p['p_entail'] for p in ps); c = max(p['p_contradict'] for p in ps)
    if e >= T_E and e >= c: return 'supported'
    if c >= T_C: return 'contradicted'
    return 'insufficient_evidence'


for split in sys.argv[1:]:
    if split.startswith('--'): continue
    rows = json.load(open(f'{ROOT}/eval/reports/hybrid__verify__{split}__c2289.json'))['rows']
    gold, base, new = [], [], []
    n_blocked = n_claims_gated = 0
    print(f'\n######## {split}')
    for r in rows:
        c = claims[r['claim_id']]
        texts = {str(ch.id): ch.text for ch in Chunk.objects.filter(id__in=[p['chunk_id'] for p in r['passages']])}
        kept, blocked = [], []
        for p in r['passages']:
            gated = p['form'] == '10-Q' and mismatch(c.text, texts[p['chunk_id']])
            (blocked if gated else kept).append(p)
        b = verdict(r['passages']); assert b == r['predicted'], (r['claim_id'], b, r['predicted'])
        n = verdict(kept)
        gold.append(c.label); base.append(b); new.append(n)
        n_blocked += len(blocked); n_claims_gated += bool(blocked)
        if blocked and (show or b != n):
            print(f'== [{c.label}] {b} -> {n} | {c.text}')
            for p in blocked:
                t = ' '.join(texts[p['chunk_id']].split())
                m = re.search(r'(three|six|nine) months ended', t, re.I)
                lo = max(0, m.start() - 60) if m else 0
                print(f'   BLOCKED {p["form"]} {p["period_end"]} e={p["p_entail"]:.2f} c={p["p_contradict"]:.2f} '
                      f'gold={p["is_relevant"]} :: ...{t[lo:lo+260]}...')
    for name, pred in (('base', base), ('gate', new)):
        s = classification_scores(gold, pred)
        per = ' '.join(f"{v[:4]} F1 {m['f1']:.2f}" for v, m in s['per_class'].items())
        print(f'{name}: acc {s["accuracy"]:.3f} macroF1 {s["macro_f1"]:.3f} | {per}')
    fixed = sum(b != g and n == g for g, b, n in zip(gold, base, new))
    broken = sum(b == g and n != g for g, b, n in zip(gold, base, new))
    print(f'fixed {fixed} broken {broken}; claims with a blocked passage {n_claims_gated}; passages blocked {n_blocked}; '
          f'annual claims {sum(claim_is_annual(claims[r["claim_id"]].text) for r in rows)}')
