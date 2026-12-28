"""Validate paired seed reports and summarize separate food and alarm outcomes."""
import argparse
import json
from pathlib import Path
import statistics
from ecology_memory import ARMS,SEEDS,SPECIES,CASES,pens
from ecology_population import require


def compare(root):
    grouped={}
    identity=None
    model_hash=None
    for arm,(mode,memory) in ARMS.items():
        worlds=[]
        for seed in SEEDS:
            d=json.loads((root/f'{seed}-{arm}.json').read_text())
            hashes=dict(d['sha256'])
            model=hashes.pop('model')
            if identity is None:identity=hashes
            if model_hash is None and mode=='model':model_hash=model
            require(hashes==identity and bool(model)==(mode=='model')
                    and (not model or model_hash==model),('different inputs',arm,seed))
            require((d['seed'],d['arm'],d['memory'])==(seed,arm,memory),(arm,seed))
            require(len(d['samples'])==len(SPECIES)*len(CASES) and d['alive']==9 and d['deaths']==0,d['seed'])
            for tag,name,case,_,_,uid,_ in pens(seed):
                row=d['samples'][tag]
                require((row['species'],row['case'],row['uuid'])==(name,case,uid),tag)
                require(row['learned']==(memory=='adaptive') and row['consumed']>0,tag)
                require((case=='present' or row['gained']==0) and
                        bool(row['gained'])==(row['meal_tick'] is not None),tag)
                require(row['threat']==(case=='present' and name!='pig') and
                        bool(row['forecasts'])==(mode=='model' and row['threat']),tag)
            worlds.append(d)
        totals={}
        for name in SPECIES:
            rows=[r for world in worlds for r in world['samples'].values() if r['species']==name]
            active=[r for r in rows if r['case']=='present']
            ticks=[r['meal_tick'] for r in active if r['meal_tick'] is not None]
            fleeing=[r for r in rows if 'flee_tick' in r]
            totals[name]=dict(meals=len(ticks),opportunities=len(active),meal_ticks=ticks,
                removed_forgotten=sum(r['case']=='removed' and r['remaining']==0 and r['miss_tick'] is not None for r in rows),
                blocked_forgotten=sum(r['case']=='blocked' and r['miss_tick'] is not None for r in rows),
                threats=sum(r['threat'] for r in rows),
                reactions=sum(r['threat'] for r in fleeing),
                false_alarms=sum(not r['threat'] for r in fleeing),
                negative_controls=sum(not r['threat'] for r in rows),
                reaction_ticks=[r['flee_tick'] for r in fleeing],injuries=sum(r['damage'] for r in rows),
                forecasts=sum(r['forecasts'] for r in rows),changed=sum(r['changed'] for r in rows))
        grouped[arm]=dict(species=totals,deaths=sum(d['deaths'] for d in worlds),
            ai_p95_ms=[d['ai_p95_ms'] for d in worlds],
            median_p95_ms=statistics.median(d['ai_p95_ms'] for d in worlds))
    return dict(worlds=len(ARMS)*len(SEEDS),seeds=SEEDS,sha256=dict(identity,model=model_hash),arms=grouped)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    args=parser.parse_args()
    print(json.dumps(compare(args.root),indent=2))
