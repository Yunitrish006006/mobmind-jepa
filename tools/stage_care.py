"""Follow registered parents, stop at a wall, and interrupt on visible danger."""
from ecology_population import fields, require
from stage_grass import spawn, pen
from stage_flight import condition


def row(bench,tag):
    actor,=[fields(line) for line in bench.query(f'execute as @e[tag={tag}] run jepa inspect')
            if line.startswith('id=')]
    return {key:actor[key] for key in ('species','id','age_ticks','parent_a','parent_b','lineage',
                                       'goal','driver','family_id','nutrition','consumed')}


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false')
    results={}
    for x,kind in [(-22,'cow'),(22,'sheep')]:
        bench.query(pen(x),f'fill {x-1} 189 -1 {x+1} 189 1 grass_block',
                    spawn(kind,x-1,kind+'a'),spawn(kind,x+1,kind+'b'),
                    f'execute as @e[type={kind}] run jepa needs 90 0')
    bench.sprint(400)
    for x,kind in [(-22,'cow'),(22,'sheep')]:
        bench.query(f'tag @e[type={kind},tag=!{kind}a,tag=!{kind}b] add {kind}kid',
                    f'fill {x-7} 189 -2 {x+7} 194 2 stone hollow',
                    f'fill {x} 190 -1 {x} 193 1 stone',
                    pen(x+13),
                    f'tp @e[tag={kind}a] {x-4.5} 190 0.5',f'tp @e[tag={kind}b] {x+13.5} 190 0.5',
                    f'tp @e[tag={kind}kid] {x+5.5} 190 0.5',
                    f'execute as @e[type={kind}] run jepa needs 0 0')
    bench.sprint(40)
    for x,kind in [(-22,'cow'),(22,'sheep')]:
        child=row(bench,kind+'kid')
        adult=row(bench,kind+'a')
        require(adult['lineage'] in (child['parent_a'],child['parent_b']) and
                child['family_id']==adult['family_id']=='-1',(child,adult))
        results[kind]=dict(blocked=[child,adult])
        # Put an unrelated adult closer than either parent.
        bench.query(f'fill {x} 190 -1 {x} 193 1 air',spawn(kind,x+2,kind+'stranger',z=1),
                    f'tp @e[tag={kind}a] {x-4.5} 190 0.5',f'tp @e[tag={kind}kid] {x+5.5} 190 0.5')
    start=bench.game_time()
    for i in range(16):
        bench.sprint(5)
        for kind,trial in results.items():
            child=row(bench,kind+'kid')
            adult=row(bench,kind+'a')
            if child['goal']=='rejoin':
                require(child['driver']=='ecology' and child['family_id']==adult['id'],child)
                trial['follow']=child
            if adult['goal']=='tend':
                require(adult['driver']=='ecology' and adult['family_id']==child['id'],adult)
                trial['return']=adult
            if 'near_tick' not in trial and condition(bench,
                    f'as @e[tag={kind}kid] at @s if entity @e[tag={kind}a,distance=..4]'):
                trial['near_tick']=bench.game_time()-start
        if all('near_tick' in trial for trial in results.values()):
            break
    for kind,trial in results.items():
        require('follow' in trial and 'return' in trial and 'near_tick' in trial,trial)
    for x,kind in [(-22,'cow'),(22,'sheep')]:
        bench.query(f'tp @e[tag={kind}a] {x-4.5} 190 0.5',f'tp @e[tag={kind}kid] {x+5.5} 190 0.5 90 0',
                    spawn('wolf',x+3,kind+'danger','NoAI:1b,'))
    bench.sprint(15)
    for kind,trial in results.items():
        child=row(bench,kind+'kid')
        require(child['goal']=='flee' and child['family_id']=='-1',child)
        trial['threat']=child
    return results
