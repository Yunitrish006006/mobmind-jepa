"""Pair complete hunt-search replays and keep the sealed negative controls separate."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from compare_species import ARMS, bench, require, validate_seeds


def paired(off, on, probes):
    key='probes' if probes else 'pairs'
    pairs=list(zip(off[key],on[key],strict=True))
    expected=[]
    for seed in off['seeds']:
        if probes:
            cases=bench.hunt_probes(seed)
        else:
            cases=bench.matrix(seed,False)+bench.matrix(seed,True)
        expected.extend(dict(seed=seed,**c) for c in cases)
    for (a,b),case in zip(pairs,expected,strict=True):
        for row in (a,b):
            require(all(row[k]==v for k,v in case.items()), 'unexpected trial')
            bench.check_rotation(case,dict(rotation=row.get('observed_rotation')))
            require(len(bytes.fromhex(row['start_sha256']))==32, 'invalid start hash')
        require({k:v for k,v in a.items() if k not in ARMS}==
                {k:v for k,v in b.items() if k not in ARMS}, 'changed fixture or start')
    return pairs


def totals(rows):
    seen=[o['seen_tick'] for o in rows if o['seen_tick'] is not None]
    hits=[o['hit_tick'] for o in rows if o['hit_tick'] is not None]
    work=Counter()
    for row in rows:
        work.update(row['work'])
    return dict(seen=len(seen), median_seen_tick=median(seen) if seen else None,
                hit=len(hits), median_hit_tick=median(hits) if hits else None,
                success=sum(r['success'] for r in rows),
                failures=dict(Counter(r['outcome'] for r in rows if not r['success'])),
                **work)


def summarize(pairs, arm):
    rows=[(a[arm],b[arm]) for a,b in pairs]
    summary=dict(attempts=len(rows),gains=sum(not a['success'] and b['success'] for a,b in rows),
                 losses=sum(a['success'] and not b['success'] for a,b in rows),
                 slower=sum(a['success'] and b['success'] and a['end_tick']<b['end_tick'] for a,b in rows),
                 changed=sum(a!=b for a,b in rows))
    for i,mode in enumerate(('off','on')):
        outcomes=[r[i] for r in rows]
        if outcomes and 'hit_tick' in outcomes[0]:
            summary[mode]=totals(outcomes)
        else:
            summary[mode]=dict(success=sum(o['success'] for o in outcomes))
    if rows and 'hit_tick' in rows[0][0]:
        completed=[r for r in rows if r[0]['success'] and r[1]['success']]
        summary['both_completed']=dict(count=len(completed))
        for i,mode in enumerate(('off','on')):
            summary['both_completed'][mode]=totals([r[i] for r in completed])
    return summary


def report(off,on):
    require((off['hunt_search_mode'],on['hunt_search_mode'])==('off','on'), 'expected off and on')
    require(off['food_search_mode']==on['food_search_mode']=='off', 'food search must be off')
    for field in ('sha256','versions','seeds','ticks','deadlines','settings','mode','memory','rebirth','floor'):
        require(off[field]==on[field], 'mismatched '+field)
    validate_seeds(off['seeds'])
    matrix=paired(off,on,False)
    probes=paired(off,on,True)
    groups={'other':[(a,b) for a,b in matrix if a['task']!='occluded']}
    regressions=[]
    for a,b in groups['other']:
        for arm in ARMS:
            before,after=a[arm],b[arm]
            if before['success'] and (not after['success'] or after['end_tick']>before['end_tick']):
                regressions.append(dict(seed=a['seed'],species=a['species'],task=a['task'],arm=arm,
                                        before=before['end_tick'],after=after['end_tick'],outcome=after['outcome']))
    for a,b in matrix+probes:
        if a['task']=='occluded':
            layout=a.get('layout','pillar')
            if layout=='sealed':
                for row in (a,b):
                    for arm in ARMS:
                        outcome=row[arm]
                        require(outcome['outcome']=='timeout' and outcome['seen_tick'] is None
                                and outcome['hit_tick'] is None and not outcome['bites']
                                and not outcome['target_damage'], 'invalid negative control')
            groups.setdefault(layout+':'+a['species'],[]).append((a,b))
            if layout!='sealed':
                groups.setdefault('reachable',[]).append((a,b))
                groups.setdefault('reachable:'+a['species'],[]).append((a,b))
                if 'layout' in a:
                    groups.setdefault('alternate',[]).append((a,b))
    return dict(seeds=off['seeds'],sha256=off['sha256'],paired=len(matrix),probes=len(probes),
                other_regressions=regressions,
                groups={group:{arm:summarize(rows,arm) for arm in ARMS} for group,rows in groups.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('off',type=Path)
    parser.add_argument('on',type=Path)
    args=parser.parse_args()
    print(json.dumps(report(json.loads(args.off.read_text()),json.loads(args.on.read_text())),indent=2))
