"""Fixed workload shared by the alpha.3 baseline and feeding candidates.

This is a short synchronous AI cost sample with no players. It is not a TPS
gate. Keep both versions' pens, demand, no-griefing and resource clock equal.
"""
from ecology_population import fields, require

COUNT = 96


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false')
    for row in range(6):
        commands=[]
        for col in range(16):
            i=16*row+col
            x,z=-45+6*col,-12+5*row
            kind,base,plant=(('pig','farmland','carrots[age=7]'),('sheep','grass_block',None),
                             ('chicken','dirt','short_grass'),('rabbit','grass_block',None))[i%4]
            commands += [f'fill {x-1} 189 {z-1} {x+1} 193 {z+1} stone hollow',
                         f'setblock {x} 189 {z} {base}']
            if plant:
                commands.append(f'setblock {x} 190 {z} {plant}')
            commands.append(f'summon {kind} {x+.5} 190 {z+.5} '
                            f'{{PersistenceRequired:1b,OnGround:1b,Age:0,UUID:[I;401,2,3,{i+1}],Tags:["sample"]}}')
        bench.query(*commands)
    # An initial meal warms up path and food checks. Repeating the same
    # stimulus on depleted patches exercises negative searches and recovery.
    start=bench.game_time()
    samples=[]
    for cycle in range(5):
        bench.query('execute as @e[tag=sample] run jepa needs 90 0')
        bench.sprint(240)
        perf,=[fields(r) for r in bench.query('jepa performance') if r.startswith('profile=')]
        total,=[fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=')]
        require(int(total['living'])==COUNT and total['deaths']==total['births']=='0',total)
        require(perf['profile']=='FULL' and perf['pending_ai']=='0',perf)
        samples.append(dict(elapsed=bench.game_time()-start,used=int(total['food_used']),
                            ai_p95_ms=float(perf['ai_tick_p95'].removesuffix('ms'))))
    actors=[fields(r) for r in bench.query('execute as @e[tag=sample] run jepa inspect') if r.startswith('id=')]
    require(len(actors)==COUNT and all(int(a['consumed'])>=12000 and int(a['decisions'])>=110 for a in actors),
            [(a['species'],a['consumed'],a['decisions']) for a in actors][:8])
    require(sum(int(a['consumed']) for a in actors)==samples[-1]['used'],samples)
    return dict(actors=COUNT,min_decisions=min(int(a['decisions']) for a in actors),samples=samples,
                chews=sum(int(a['chews']) for a in actors) if 'chews' in actors[0] else None)
