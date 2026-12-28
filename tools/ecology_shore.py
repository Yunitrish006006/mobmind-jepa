"""Check original species, then resume a land-to-water foraging trip after a restart."""
import argparse
import json
from pathlib import Path
import tempfile

from ecology_species import plants, native_calf, wolf_pup, hunt_and_forage
from ecology_stages import LAB, digest, launch, prepare, require
from stage_flight import condition, one

TURTLE='type=turtle,tag=shore'


def before(bench):
    original=dict(plants=plants(bench),calf=native_calf(bench),pup=wolf_pup(bench),access=hunt_and_forage(bench))
    bench.query('kill @e[type=!player]')
    bench.sprint(30)
    bench.query('fill -40 188 -2 -31 194 2 stone hollow',
                'fill -39 189 -1 -37 189 1 stone',
                'fill -36 189 -1 -32 189 1 water',
                'fill -34 189 -1 -32 189 1 seagrass',
                'fill -36 190 -1 -36 193 1 stone',
                'summon turtle -36.8 190 0.5 {Tags:["shore"],OnGround:1b,Age:0,PersistenceRequired:1b}',
                'execute as @e[tag=shore] run jepa needs 90 0')
    bench.sprint(60)
    turtle=one(bench,TURTLE)
    require(turtle['consumed']=='0' and condition(bench,'at @e[tag=shore] if block ~ ~-1 ~ stone'),turtle)
    return dict(original=original,shore=turtle)


def after(bench,state):
    turtle=one(bench,TURTLE)
    require(turtle['lineage']==state['shore']['lineage'] and turtle['nutrition']=='0',turtle)
    # Only the wall changes. Do not teleport the turtle, move the food or drain the pool.
    bench.query('fill -36 190 -1 -36 193 1 air')
    for i in range(40):
        bench.sprint(20)
        fed=one(bench,TURTLE)
        if int(fed['consumed'])>=6000:
            break
    require(fed['lineage']==turtle['lineage'] and int(fed['consumed'])==int(fed['nutrition'])>=6000
            and fed['last_meal']=='block' and any(condition(bench,'at @e[tag=shore] if block ~ ~ ~ '+block)
            for block in ('water','seagrass')),fed)
    return dict(swimmer=fed,poll_ticks=(i+1)*20)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=LAB/'reports')
    args=parser.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=LAB,prefix='shore-') as temp:
        lab=Path(temp)
        prepare(lab,args.jar,10104,'model')
        result=launch(lab,args.output/'shore.log',False,before,'model')
        reloaded=launch(lab,args.output/'shore-restart.log',True,lambda b: after(b,result),'model')
    report=dict(suite='shore',seed=10104,passed=True,result=result,reloaded=reloaded,
                jar_sha256=digest(args.jar),driver_sha256=digest(Path(__file__)))
    (args.output/'shore.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS shore')
