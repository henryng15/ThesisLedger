"""Cited passage before and after a retrieval change, for claims whose verdict changed.

    python eval/analysis/compare_citations.py BASE.json NEW.json
"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, ROOT + '/backend']
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django; django.setup()
from apps.ledger.models import Chunk
from eval.analyze import claims_by_id

cl = claims_by_id()
a, b = ({r['claim_id']: r for r in json.load(open(p))['rows']} for p in sys.argv[1:3])


def show(tag, r):
    ps = {p['chunk_id']: p for p in r['passages']}
    p = ps.get(r.get('chunk_id'))
    gold_k = sum(bool(x['is_relevant']) for x in r['passages'])
    if not p:
        print(f'   {tag}: {r["predicted"]} (no citation; gold passages in top-5: {gold_k})'); return
    t = ' '.join(Chunk.objects.get(id=p['chunk_id']).text.split())
    print(f'   {tag}: {r["predicted"]} {p["form"]} {p["period_end"]} e={p["p_entail"]:.2f} c={p["p_contradict"]:.2f} '
          f'gold={p["is_relevant"]} (gold in top-5: {gold_k}) :: {t[:230]}')


for k in a:
    if a[k]['predicted'] == b[k]['predicted']: continue
    c = cl[k]
    mark = 'FIXED' if b[k]['predicted'] == c.label else ('BROKEN' if a[k]['predicted'] == c.label else 'CHANGED')
    print(f'== {mark} [{c.label}] {c.text}')
    show('before', a[k]); show('after ', b[k])
