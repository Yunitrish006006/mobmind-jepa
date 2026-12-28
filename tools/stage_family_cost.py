"""24 families with equal initial distance. Measure AI scheduling and reunion work."""
from ecology_population import fields,require
from stage_grass import spawn


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false')
    pens=[]
    for row in range(4):
        for col in range(6):
            x,z=-40+16*col,-12+8*row
            kind='cow' if (col+row)%2==0 else 'sheep'
            idx=6*row+col
            pens.append((x,z,idx,kind))
            bench.query(f'fill {x-2} 189 {z-2} {x+2} 194 {z+2} stone hollow',
                        f'fill {x-1} 189 {z-1} {x+1} 189 {z+1} grass_block',
                        *(spawn(kind,x+side,f'p{idx}',f'UUID:[I;105,{idx},{side},1],',z=z) for side in (-1,1)))
    bench.query('execute as @e[type=!player] run jepa needs 90 0')
    bench.sprint(500)
    tally,=[fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=')]
    require(tally['births']=='24' and tally['living']=='72',tally)
    for x,z,i,kind in pens:
        bench.query(f'tag @e[type={kind},tag=!p{i},x={x-1},y=190,z={z-1},dx=2,dy=3,dz=2] add k{i}',
                    f'fill {x-7} 189 {z-2} {x+7} 194 {z+2} stone hollow')
    queries=[]
    for x,z,i,kind in pens:
        queries.extend((f'tp @e[tag=p{i}] {x-4.5} 190 {z+.5}',f'tp @e[tag=k{i}] {x+5.5} 190 {z+.5} 90 0'))
    start=bench.game_time()
    samples=[]
    for cycle in range(6):
        bench.query(*queries,'execute as @e[type=!player] run jepa needs 0 0')
        bench.sprint(50)
        near=bench.query(*(f'execute as @e[tag=k{i}] at @s if entity @e[tag=p{i},distance=..4] run jepa ecology'
                           for _,_,i,_ in pens))
        stats,=[fields(r) for r in bench.query('jepa performance') if r.startswith('profile=')]
        require(stats['pending_ai']=='0' and stats['profile']=='FULL',stats)
        samples.append(dict(elapsed=bench.game_time()-start,near=len(near),
                            ai_p95_ms=float(stats['ai_tick_p95'].removesuffix('ms'))))
    actors=[fields(r) for r in bench.query('execute as @e[type=!player] run jepa inspect') if r.startswith('id=')]
    require(len(actors)==72 and all(int(a['decisions'])>0 for a in actors),len(actors))
    return dict(pens=len(pens),actors=len(actors),min_decisions=min(int(a['decisions']) for a in actors),
                samples=samples,near_total=sum(s['near'] for s in samples))


if __name__=='__main__':
    import argparse
    from pathlib import Path
    import ecology_stages as stages

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--port',type=int,default=25592)
    args=parser.parse_args()
    stages.LAB.mkdir(exist_ok=True,parents=True)
    stages.run('family_cost',args.jar,10201,args.output,'model',args.port)
