"""Check matching starts and compare both settings on the same three policies."""
import argparse
import json
from pathlib import Path
from statistics import median

from compare_species import ARMS, bench, validate_seeds


def summarize(rows, arm):
    pairs = [(a[arm], b[arm]) for a, b in rows]
    result = dict(attempts=len(pairs), gains=sum(not a['success'] and b['success'] for a,b in pairs),
                  losses=sum(a['success'] and not b['success'] for a,b in pairs))
    for i, mode in enumerate(('off', 'on')):
        outcomes = [p[i] for p in pairs]
        metrics = dict(success=sum(o['success'] for o in outcomes))
        if outcomes and 'work' in outcomes[0]:
            seen = [o['seen_tick'] for o in outcomes if o['seen_tick'] is not None]
            metrics.update(seen=len(seen), median_seen_tick=median(seen) if seen else None,
                           **{k:sum(o['work'][k] for o in outcomes) for k in outcomes[0]['work']})
        result[mode] = metrics
    return result


def report(off, on):
    if (off['food_search_mode'],on['food_search_mode']) != ('off','on'):
        raise ValueError('need off and on reports in that order')
    for k in ('sha256','versions','seeds','ticks','deadlines','settings','mode','memory','rebirth','floor'):
        if off[k]!=on[k]:
            raise ValueError('mismatched '+k)
    pairs=list(zip(off['pairs'],on['pairs'],strict=True))
    seen=set()
    for a,b in pairs:
        key=(a['seed'],a['task'],a['lane'])
        if key in seen or len(a['start_sha256'])!=64 or (
                {k:v for k,v in a.items() if k not in ARMS} != {k:v for k,v in b.items() if k not in ARMS}):
            raise ValueError('changed or duplicate trial '+str(key))
        seen.add(key)
    validate_seeds(off['seeds'])
    expected={(seed,c['task'],c['lane']) for seed in off['seeds']
              for challenge in (False,True) for c in bench.matrix(seed,challenge)}
    if seen!=expected:
        raise ValueError('incomplete worlds')
    groups={'other':[(a,b) for a,b in pairs if a['task']!='search']}
    for a,b in pairs:
        if a['task']=='search':
            groups.setdefault(a['species'],[]).append((a,b))
    return dict(seeds=off['seeds'],sha256=off['sha256'],paired=len(pairs),
                groups={k:{arm:summarize(rows,arm) for arm in ARMS} for k,rows in groups.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('off',type=Path)
    parser.add_argument('on',type=Path)
    args=parser.parse_args()
    print(json.dumps(report(json.loads(args.off.read_text()),json.loads(args.on.read_text())),indent=2))
