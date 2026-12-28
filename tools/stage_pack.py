"""Trusted wolves may close on a hunting peer. They still find their own prey."""
from ecology_population import fields,require
from stage_grass import spawn
from stage_flight import condition

SOCIAL='alarm'


def one(bench,tag):
    a,=[fields(r) for r in bench.query(f'execute as @e[tag={tag}] run jepa inspect') if r.startswith('id=')]
    return {k:a[k] for k in 'goal seen driver tamed company_strength company_scans pack_assists consumed damage bites hits'.split()}


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false','gamerule minecraft:mob_drops false',
                'fill -16 189 -2 10 195 2 stone hollow',
                'fill -9 190 -1 -5 194 1 stone',
                'fill -8 190 0 -6 193 0 air',
                spawn('wolf',-6,'lead','UUID:[I;107,1,1,1],Rotation:[-90f,0f],'),
                spawn('wolf',-8,'helper','UUID:[I;107,1,1,2],Rotation:[90f,0f],'),
                'execute as @e[type=wolf] run jepa needs 0 100')
    bench.sprint(80)
    friends=[one(bench,t) for t in ('lead','helper')]
    require(all(int(a['company_strength'])>=3 and a['tamed']=='false' for a in friends),friends)
    bench.query('fill -9 190 -1 -5 193 1 air','tp @e[tag=lead] -4.5 190 0.5 -90 0','tp @e[tag=helper] -10.5 190 0.5 90 0',
                spawn('cow',3,'quarry','UUID:[I;107,1,1,3],Rotation:[-90f,0f],'),
                'attribute @e[tag=quarry,limit=1] minecraft:movement_speed base set 0',
                'execute as @e[tag=quarry] run jepa needs 0 0',
                'execute as @e[type=wolf] run jepa needs 90 0')
    cue=None
    for _ in range(15):
        bench.sprint(4)
        a=one(bench,'helper')
        if a['goal']=='group' and int(a['pack_assists'])>0:
            cue=a
            break
    require(cue is not None and cue['consumed']==cue['hits']=='0' and cue['seen']!='cow',a)
    start=bench.game_time()
    approach=None
    for _ in range(20):
        bench.sprint(4)
        if approach is None and condition(bench,'if entity @e[tag=helper,x=-7.5,y=190,z=-1,dx=16,dy=4,dz=3]'):
            approach=dict(tick=bench.game_time()-start,actor=one(bench,'helper'))
    wolves=[one(bench,t) for t in ('lead','helper')]
    require(approach is not None,wolves)
    total=sum(int(a['consumed']) for a in wolves)
    require(0<total<=12000 and all(int(a['consumed'])<=3000*int(a['bites']) for a in wolves),wolves)
    return dict(friends=friends,cue=cue,approach=approach,wolves=wolves,total=total)
