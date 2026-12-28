"""Paired 72-sheep movement and cost check. No food or threats in either arm."""
from ecology_population import fields,require
from stage_grass import spawn

SOCIAL='off'


def run(bench):
    pens=[]
    for i in range(36):
        x,z=-40+16*(i%6),-12+5*(i//6)
        pens.append((x,z,i))
        bench.query(f'fill {x-7} 189 {z-2} {x+7} 194 {z+2} stone hollow',
                    spawn('sheep',x-1,f'a{i}',f'UUID:[I;107,2,{i},1],',z=z),
                    spawn('sheep',x+1,f'b{i}',f'UUID:[I;107,2,{i},2],',z=z))
    bench.query('execute as @e[type=sheep] run jepa needs 0 100')
    bench.sprint(85)
    origin=bench.game_time()
    samples=[]
    for _ in range(6):
        bench.query(*(c for x,z,i in pens for c in (
                    f'tp @e[tag=a{i}] {x-3.5} 190 {z+.5} -90 0',
                    f'tp @e[tag=b{i}] {x+3.5} 190 {z+.5} 90 0')),
                    'execute as @e[type=sheep] run jepa needs 0 0')
        bench.sprint(64)
        rows=bench.query(*(f'execute as @e[tag=b{i}] at @s if entity @e[tag=a{i},distance=..4] run jepa ecology'
                           for _,_,i in pens))
        perf,=[fields(r) for r in bench.query('jepa performance') if r.startswith('profile=')]
        require(perf['pending_ai']=='0' and perf['social']==SOCIAL and perf['profile']=='FULL',perf)
        samples.append(dict(tick=bench.game_time()-origin,near=len(rows),
                            ai_p95_ms=float(perf['ai_tick_p95'].removesuffix('ms'))))
    actors=[fields(r) for r in bench.query('execute as @e[type=sheep] run jepa inspect') if r.startswith('id=')]
    require(len(actors)==72 and all(a['damage']==a['consumed']=='0' for a in actors),len(actors))
    scans=[int(a.get('company_scans',0)) for a in actors]
    require(max(scans)<=24 and bool(min(scans))==(SOCIAL!='off'),scans)
    return dict(social=SOCIAL,actors=len(actors),samples=samples,near_total=sum(t['near'] for t in samples),
                min_decisions=min(int(a['decisions']) for a in actors),max_scans=max(scans),
                scans=sum(scans),moves=sum(int(a.get('company_moves',0)) for a in actors),
                bonds=int(perf['social_bonds']),alarms=int(perf['social_alarms']))


if __name__=='__main__':
    import argparse
    from pathlib import Path
    import ecology_stages as stages
    import stage_flock_cost as suite

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--port',type=int,default=25592)
    args=parser.parse_args()
    stages.LAB.mkdir(exist_ok=True,parents=True)
    for arm in ('off','alarm'):
        suite.SOCIAL=arm
        stages.run('flock_cost',args.jar,10701,args.output/arm,'model',args.port)
