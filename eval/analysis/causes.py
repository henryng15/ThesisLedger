"""Assign each verify-report error one evidenced cause (see eval/analysis/c2289-errors.md).

    python eval/analysis/causes.py dev train test
    EVAL_CONFIG=rerank_bge-v2-m3 python eval/analysis/causes.py dev
"""
import json, os, sys
from collections import Counter
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0]=[ROOT,ROOT+'/backend',os.path.dirname(__file__)]
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django; django.setup()
from apps.ledger.models import Chunk
from eval.analyze import claims_by_id
from periods import mismatch, claim_is_annual
cl=claims_by_id()
CONFIG = os.environ.get('EVAL_CONFIG', 'hybrid')
for split in sys.argv[1:]:
    rows=json.load(open(f'{ROOT}/eval/reports/{CONFIG}__verify__{split}__c2289.json'))['rows']
    causes=Counter(); lucky=0; correct_cited=0
    for r in rows:
        c=cl[r['claim_id']]; ps={p['chunk_id']:p for p in r['passages']}
        chosen=ps.get(r.get('chunk_id'))
        if r['predicted']==c.label:
            if chosen and c.has_gold_evidence:
                correct_cited+=1; lucky+= chosen['is_relevant'] is False
            continue
        text=Chunk.objects.get(id=chosen['chunk_id']).text if chosen else ''
        gold_k=any(p['is_relevant'] for p in r['passages']) if c.has_gold_evidence else None
        if chosen and chosen['form']=='10-Q' and mismatch(c.text,text): k='interim period, explicit'
        elif c.has_gold_evidence and not gold_k: k='gold outside top-5'
        elif c.has_gold_evidence and (chosen is None or chosen['is_relevant']): k='gold present, verdict wrong'
        elif c.has_gold_evidence: k='non-gold passage drove verdict'
        elif chosen and chosen['form']=='10-Q' and claim_is_annual(c.text): k='unknown (10-Q passage, period not explicit)'
        else: k='unknown'
        causes[(c.label,r['predicted'],k)]+=1
    print(f'## {split}: {sum(causes.values())} errors; correct non-NEI verdicts with gold evidence: {correct_cited}, of which cite a non-gold passage: {lucky}')
    for (g,p,k),n in sorted(causes.items(), key=lambda x:(x[0][2],x[0][0])): print(f'  {n:>2}  {k:<45} {g} -> {p}')
    agg=Counter(); [agg.update({k:n}) for (g,p,k),n in causes.items()]
    print('  totals:', dict(agg))
