"""Offline retrieval effect of rerankers: reorder the candidate union by reranker score.

Reads the candidate pools (eval/analysis/candidate_pool.py --out) and the scores
from ml/reranker/score.py. The baseline is the production hybrid order at POOL=30
(the fused rank restricted to the POOL=30 union). Reranking either the POOL=30
union or the POOL=50 union. Gold is a string match, so these are approximate.

    python eval/analysis/rerank_offline.py ml/data/reranker/pools.jsonl ml/artifacts/reranker/scores_*.jsonl
"""
import json, sys
from pathlib import Path


def first_rank(flags):
    return next((i + 1 for i, f in enumerate(flags) if f), None)


def metrics(ranks):
    n = len(ranks)
    out = {f'S@{k}': sum(r is not None and r <= k for r in ranks) / n for k in (1, 5, 10)}
    out['MRR'] = sum(1 / r for r in ranks if r) / n
    return out


def baseline_order(cands, pool):
    # Production: RRF over dense[:pool] and lexical[:pool]. Re-fuse restricted to that union.
    sub = [c for c in cands if (c['dense_rank'] or 999) <= pool or (c['lexical_rank'] or 999) <= pool]
    def rrf(c):
        return sum(1 / (60 + r) for r in (c['dense_rank'], c['lexical_rank']) if r and r <= pool)
    return sorted(sub, key=lambda c: -rrf(c))


pools = [json.loads(l) for l in open(sys.argv[1])]
models = {Path(p).stem.replace('scores_', ''): {json.loads(l)['claim_id']: json.loads(l)['scores'] for l in open(p)}
          for p in sys.argv[2:]}
for split in ('dev', 'train', 'test'):
    rows = [r for r in pools if r['split'] == split and any(c['is_relevant'] is not None for c in r['candidates'])]
    if not rows: continue
    table = {}
    table['hybrid (baseline, pool 30)'] = [first_rank([c['is_relevant'] for c in baseline_order(r['candidates'], 30)]) for r in rows]
    for name, scores in models.items():
        for pool in (30, 50):
            ranks = []
            for r in rows:
                cands = baseline_order(r['candidates'], pool)
                s = scores[r['claim_id']]
                ranks.append(first_rank([c['is_relevant'] for c in sorted(cands, key=lambda c: -s[c['chunk_id']])]))
            table[f'{name} rerank pool {pool}'] = ranks
    tag = ' (exploratory)' if split == 'test' else ''
    print(f'## {split}{tag}: {len(rows)} claims with gold evidence')
    base = table['hybrid (baseline, pool 30)']
    for name, ranks in table.items():
        m = metrics(ranks)
        gain = sum((r or 999) <= 5 < (b or 999) for r, b in zip(ranks, base))
        loss = sum((b or 999) <= 5 < (r or 999) for r, b in zip(ranks, base))
        print(f'  {name:<28} ' + ' '.join(f'{k} {v:.3f}' for k, v in m.items()) + f'   top-5 gained {gain} lost {loss}')
