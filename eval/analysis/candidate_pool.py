"""Where does gold evidence sit before the top-k cut? Dense, lexical and their RRF fusion.

Production hybrid_rrf (apps/ingestion/search.py) takes the top POOL of dense and
the top POOL of lexical (default 30 each), fuses them by reciprocal rank and cuts
to k=5. So "the pool" is a union of up to 2*POOL chunks whose fused order is only
defined over that union. This script rebuilds that exactly for POOL=30 and 50 and
reports, per split, for claims with gold evidence:

  - first-gold rank in the dense list, the lexical list (ranked to depth 100) and the fused list
  - whether any gold chunk is in the candidate union at POOL=30/50 (a reranker's ceiling)

Gold is a string match on the claim's evidence patterns: another passage could be
valid evidence without the exact string, so "no gold" is an upper bound on misses.

    python eval/analysis/candidate_pool.py dev train test --out /tmp/pools.jsonl
"""
import argparse, json, os, sys
from collections import Counter
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, ROOT + '/backend']
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django; django.setup()
from apps.ingestion.search import reciprocal_rank_fusion, search_chunks_lexical, search_chunks_real
from apps.ledger.models import Company
from eval.dataset import DATASET_DIR, is_relevant, load_claims, load_human_claims

DEPTH = 100


def first(flags):
    return next((i + 1 for i, f in enumerate(flags) if f), None)


def bucket(rank):
    if rank is None: return 'absent'
    for b in (1, 5, 10, 30, 50, 100):
        if rank <= b: return f'<={b}'
    return '>100'


parser = argparse.ArgumentParser()
parser.add_argument('splits', nargs='+')
parser.add_argument('--human', action='store_true', help='add the hand-written claims (test only; no gold)')
parser.add_argument('--out', help='write each claim\'s candidate union at POOL=50 (ids, texts, ranks) as JSONL')
args = parser.parse_args()

companies = {c.ticker: str(c.id) for c in Company.objects.all()}
out = open(args.out, 'w') if args.out else None
for split in args.splits:
    claims = load_claims([DATASET_DIR / 'xbrl_claims.jsonl', DATASET_DIR / 'holdout_claims.jsonl'], splits=[split])
    if args.human and split == 'test':
        claims += load_human_claims()
    stats = Counter(); n_gold = 0
    for c in claims:
        dense = search_chunks_real(companies[c.ticker], c.text, DEPTH)
        lex = search_chunks_lexical(companies[c.ticker], c.text, DEPTH)
        rel = {}
        for ch in dense + lex:
            rel.setdefault(str(ch.id), is_relevant(ch.text, c.evidence_patterns) if c.has_gold_evidence else None)
        pools = {}
        for pool in (30, 50):
            fused = reciprocal_rank_fusion([dense[:pool], lex[:pool]])
            pools[pool] = fused
        if out:
            fused = pools[50]
            dr = {str(ch.id): i + 1 for i, ch in enumerate(dense[:50])}
            lr = {str(ch.id): i + 1 for i, ch in enumerate(lex[:50])}
            out.write(json.dumps({'claim_id': c.claim_id, 'split': split, 'claim': c.text, 'label': c.label,
                                  'candidates': [{'chunk_id': str(ch.id), 'text': ch.text, 'fused_rank': i + 1,
                                                  'dense_rank': dr.get(str(ch.id)), 'lexical_rank': lr.get(str(ch.id)),
                                                  'in_pool30': ch in pools[30], 'is_relevant': rel[str(ch.id)],
                                                  'form': ch.filing.filing_type,
                                                  'period_end': ch.filing.period_end.isoformat()}
                                                 for i, ch in enumerate(fused)]}) + '\n')
        if not c.has_gold_evidence:
            continue
        n_gold += 1
        d = first([rel[str(ch.id)] for ch in dense]); l = first([rel[str(ch.id)] for ch in lex])
        f30 = first([rel[str(ch.id)] for ch in pools[30]]); f50 = first([rel[str(ch.id)] for ch in pools[50]])
        stats[('dense', bucket(d))] += 1; stats[('lexical', bucket(l))] += 1
        stats[('fused30', bucket(f30))] += 1; stats[('fused50', bucket(f50))] += 1
        stats[('top5 miss', f30 is None or f30 > 5)] += 1
        if f30 is None or f30 > 5:
            stats[('miss: gold in union30', f30 is not None)] += 1
            stats[('miss: gold in union50', f50 is not None)] += 1
    print(f'## {split}: {len(claims)} claims, {n_gold} with gold evidence')
    for name in ('dense', 'lexical', 'fused30', 'fused50'):
        row = {b: stats[(name, b)] for b in ('<=1', '<=5', '<=10', '<=30', '<=50', '<=100', 'absent')}
        cum = 0; cells = []
        for b, n in row.items():
            if b == 'absent': cells.append(f'absent {n}'); continue
            cum += n; cells.append(f'{b} {cum / n_gold:.2f}')
        print(f'  {name:<8} ' + ' | '.join(cells))
    m = stats[('top5 miss', True)]
    print(f'  fused30 top-5 misses: {m}; of these gold in the union at POOL=30: {stats[("miss: gold in union30", True)]}, '
          f'at POOL=50: {stats[("miss: gold in union50", True)]}')
