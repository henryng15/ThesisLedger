"""Print a stratified, seeded sample of 10-Q pairs for a manual label check.

For each pair: the claim and label, the nearest preceding period header in the
premise, and the text around the first evidence figure (the row label is just
before it). Judge: is the figure the claim's line item, for the claim's period?

    python eval/analysis/sample_10q_labels.py ml/data/verifier_10q/train.jsonl 6
"""
import json, random, re, sys
from collections import defaultdict

HEADER = re.compile(r"(Three|Six|Nine|Twelve) Months Ended[^$]{0,80}|(Quarter|Weeks) Ended[^$]{0,60}|"
                    r"(As of|At) [A-Z][a-z]+ \d{1,2}, \d{4}[^$]{0,40}", re.I)
rows = [json.loads(l) for l in open(sys.argv[1])]
per = int(sys.argv[2]) if len(sys.argv) > 2 else 6
groups = defaultdict(list)
for r in rows:
    groups[(r['kind'], r['label'])].append(r)
rng = random.Random(0)
n = 0
for key in sorted(groups):
    for r in rng.sample(groups[key], min(per, len(groups[key]))):
        n += 1
        t, ev = r['premise'], r.get('evidence') or []
        m = re.search(rf"(?<![\d,.]){re.escape(ev[0])}(?![\d]|[,.]\d)", t) if ev else None
        i = m.start() if m else 0
        heads = [h.group(0)[:70] for h in HEADER.finditer(t[:i])]
        print(f"[{n}] {key[0]} / {key[1]} | {r['ticker']} | {r['hypothesis']} | evidence={ev}")
        print(f"     header before figure: {heads[-1] if heads else '(none in chunk)'}")
        print(f"     ...{t[max(0, i - 160):i + 60]}...")
