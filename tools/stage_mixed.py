"""Equal resources and founder counts, varying only herd composition within each pair."""
from collections import Counter

if __package__:
    from .ecology_population import STARTS, TICKS, fields, measure, require, summarize
else:
    from ecology_population import STARTS, TICKS, fields, measure, require, summarize

PENS={'cow_rich':(-36,9),'mixed_rich':(-12,9),'cow_poor':(12,1),'mixed_poor':(36,1)}
HERDS={name:('cow','sheep','cow','sheep') if name.startswith('mixed') else ('cow',)*4 for name in PENS}


def setup():
    for index,(name,(x,patches)) in enumerate(PENS.items()):
        yield f'fill {x-2} 189 -2 {x+2} 194 2 stone hollow'
        r=int(patches==9)
        yield f'fill {x-r} 189 {-r} {x+r} 189 {r} grass_block'
        for i,((dx,dz,yaw),kind) in enumerate(zip(STARTS,HERDS[name],strict=True)):
            yield (f'summon {kind} {x+dx+.5} 190 {dz+.5} '
                   f'{{UUID:[I;10200,{index},0,{1+i}],Age:0,OnGround:1b,'
                   f'PersistenceRequired:1b,Rotation:[{yaw}f,0f],Tags:["founder"]}}')
    yield 'execute as @e[tag=founder] run jepa needs 90 0'


def census(bench):
    pens={}
    for name,(x,_) in PENS.items():
        rows=bench.query(f'execute positioned {x} 189 0 run jepa ecology stock cow 1',
                         f'execute as @e[x={x-1},y=189,z=-1,dx=2,dy=4,dz=2] run jepa inspect')
        stock,=[fields(r) for r in rows if r.startswith('stock=cow ')]
        animals=[fields(r) for r in rows if r.startswith('id=')]
        pens[name]=stock,animals
    total,=[fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    return total,pens


def run(bench):
    history={name:{} for name in PENS}
    # Hold patch count constant across layouts and disable vanilla regrowth.
    bench.query("gamerule minecraft:mob_griefing false", *setup())
    start=bench.game_time()
    samples=[]
    for target in TICKS:
        if target:
            bench.sprint(target-samples[-1]['tick'])
        elapsed=bench.game_time()-start
        require(target<=elapsed<=target+2,(target,elapsed))
        total,pens=census(bench)
        require(bench.game_time()==start+elapsed,'Unfrozen census')
        require(total['deaths']=='0',total)
        sample=measure(elapsed,total,pens,history,samples[-1] if samples else None,layout=PENS,species=HERDS)
        for name,(_,animals) in pens.items():
            counts=Counter(a['species'] for a in animals)
            if not target:
                require(counts==Counter(HERDS[name]),counts)
            require(max(counts.values())<=12,counts)  # local cap applies per species
            sample['pens'][name]['species']={kind:dict(living=n,consumed=sum(
                int(a['consumed']) for a in animals if a['species']==kind)) for kind,n in counts.items()}
        samples.append(sample)
    summary=summarize(samples,PENS)
    require(not any(row['boom'] or row['extinct'] for row in summary.values()),summary)
    for group in ('cow','mixed'):
        rich,poor=summary[group+'_rich'],summary[group+'_poor']
        require(rich['births']>0 and rich['mature_offspring']>0 and rich['consumed']>poor['consumed'],rich)
        require(poor['below_quarter'] and poor['recovered'] and poor['consumed']>12000,poor)
        require(all(a['consumed']>0 for a in rich['species'].values()),rich)
    return dict(summary=summary,samples=samples)
