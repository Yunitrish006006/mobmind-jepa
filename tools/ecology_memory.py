"""Run the same isolated meals, empty sites, walls and escape controls in fresh worlds."""
import argparse
import json
from pathlib import Path
import tempfile
from uuid import UUID
import ecology_stages as stages
from ecology_population import digest,fields,require,scale

ARMS={'rules':('rules','off'),'memory':('rules','adaptive'),
      'model':('model','off'),'combined':('model','adaptive')}
SEEDS=(630801,630802,630803)
SPECIES=('sheep','pig','rabbit')
CASES=('present','removed','blocked')


def pens(seed):
    for i,name in enumerate(SPECIES):
        for j,case in enumerate(CASES):
            x,z=(i-1)*27,(j-1)*8
            tag=f'{name}_{case}'
            uid=UUID(int=(seed<<96)+(i<<64)+(j<<32)+1)
            yield tag,name,case,x,z,str(uid),f'[I;{seed},{i},{j},1]'


def observe(bench):
    rows=[fields(s) for s in bench.query('execute as @e[tag=subject] run jepa inspect') if s.startswith('id=')]
    require(len(rows)==9 and len({a['lineage'] for a in rows})==9,len(rows))
    return {a['lineage']:a for a in rows}


def experiment(bench,seed,mode,memory):
    bench.query('gamerule minecraft:mob_griefing false','jepa memory '+memory)
    samples={}
    for tag,name,case,x,z,uid,nbt in pens(seed):
        plant='grass_block' if name=='sheep' else 'carrots[age=7]'
        base='stone' if name=='sheep' else 'farmland[moisture=7]'
        bench.query(f'fill {x-11} 189 {z-3} {x+11} 195 {z+3} stone hollow',
                    f'setblock {x+5} 195 {z} sea_lantern',f'setblock {x+5} 189 {z} {base}',
                    f'setblock {x+5} 190 {z} {plant}',
                    f'summon {name} {x+5.5} 190 {z+1.5} {{UUID:{nbt},OnGround:1b,Age:0,'
                    f'PersistenceRequired:1b,Tags:["subject","{tag}"]}}')
        samples[tag]=dict(species=name,case=case,uuid=uid)
    bench.query('execute as @e[tag=subject] run jepa needs 90 0')
    bench.sprint(85)
    fed=observe(bench)
    for tag,name,case,x,z,uid,_ in pens(seed):
        a=fed[uid]
        require(a['memory_mode']==memory and int(a['consumed'])>0 and
                int(a['learned_meals'])==(memory=='adaptive'),(tag,a))
        if case=='removed':
            bench.query(f'setblock {x+5} 190 {z} air')
        if case=='blocked':
            bench.query(f'fill {x+4} 190 {z-2} {x+4} 194 {z+2} stone')
        bench.query(f'tp {uid} {x-4.5} 190 {z+.5} -90 0',
                    f'data merge entity {uid} {{Motion:[0d,0d,0d]}}')
        samples[tag].update(learned=int(a['learned_meals']),consumed=int(a['consumed']),
                            recall=False,meal_tick=None,miss_tick=None)
    bench.query('execute as @e[tag=subject] run jepa needs 90 0')
    initial=observe(bench)
    require(all(float(a['hunger'])==90 and float(a['fatigue'])==0 for a in initial.values()),'motivation')
    start=bench.game_time()
    for _ in range(18):
        bench.sprint(9)
        elapsed=bench.game_time()-start
        current=observe(bench)
        for row in samples.values():
            a=current[row['uuid']]
            row['recall'] |= a['motion']=='recall'
            row['gained']=int(a['consumed'])-row['consumed']
            if row['gained'] and row['meal_tick'] is None:row['meal_tick']=elapsed
            if int(a['misses']) and row['miss_tick'] is None:row['miss_tick']=elapsed
            row['remaining']=int(a['places'])
            require(a['damage']==a['forecasts']=='0' and (row['case']=='present' or row['gained']==0),row)
            if row['case']=='blocked':require(row['miss_tick'] is None,row)
    # Use a different motivation for escape. Remove the walls and all meals.
    for tag,name,case,x,z,uid,_ in pens(seed):
        bench.query(f'fill {x+4} 190 {z-2} {x+5} 194 {z+2} air',
                    f'tp {uid} {x-4.5} 190 {z+.5} 90 0',
                    f'data merge entity {uid} {{Motion:[0d,0d,0d]}}')
        if case=='blocked':
            bench.query(f'fill {x-6} 190 {z-2} {x-6} 194 {z+2} stone')
        if case!='removed':
            bench.query(f'summon wolf {x-7.5} 190 {z+.5} {{NoAI:1b,PersistenceRequired:1b}}')
    bench.query('execute as @e[tag=subject] run jepa needs 0 0')
    before=observe(bench)
    require(all(float(a['hunger'])==float(a['fatigue'])==0 for a in before.values()),'threat motivation')
    start=bench.game_time()
    for _ in range(10):
        bench.sprint(9)
        elapsed=bench.game_time()-start
        current=observe(bench)
        for row in samples.values():
            a=current[row['uuid']]
            danger=row['case']=='present' and row['species']!='pig'
            row['threat']=danger
            row['forecasts']=int(a['forecasts'])
            row['damage']=int(a['damage'])
            row['escapes']=int(a.get('escapes',0))
            row['changed']=int(a['model_changed'])
            if a['goal']=='flee': row.setdefault('flee_tick',elapsed)
            if not danger:require('flee_tick' not in row and not row['forecasts'],row)
    for row in samples.values():
        require(('flee_tick' in row)==row['threat'] and
                bool(row['forecasts'])==(mode=='model' and row['threat']),row)
    perf,=[fields(r) for r in bench.query('jepa performance') if r.startswith('profile=')]
    total,=[fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=')]
    require(total['living']=='9' and total['deaths']=='0' and perf['pending_ai']=='0',total)
    return dict(samples=samples,alive=int(total['living']),deaths=int(total['deaths']),
                ai_p95_ms=float(perf['ai_tick_p95'].removesuffix('ms')))


def evaluate(jar,output,seed,arm,port):
    mode,memory=ARMS[arm]
    key=f'{seed}-{arm}'
    hashes=dict(jar=digest(jar),script=digest(Path(__file__)),driver=digest(Path(stages.__file__)),
                model=digest(scale.SERVER/'jepa/active.bin') if mode=='model' else None,
                server=digest(scale.SERVER/'server.jar'))
    with tempfile.TemporaryDirectory(dir=stages.LAB,prefix=key) as tmp:
        lab=Path(tmp)
        stages.prepare(lab,jar,seed,mode,port)
        result=stages.launch(lab,output/(key+'.log'),False,lambda b:experiment(b,seed,mode,memory),mode)
    report=dict(seed=seed,arm=arm,memory=memory,sha256=hashes,**result)
    (output/(key+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS',key,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--port',type=int,default=25592)
    parser.add_argument('--seeds',type=int,nargs='+',default=SEEDS)
    parser.add_argument('--arms',choices=list(ARMS),nargs='+',default=list(ARMS))
    args=parser.parse_args()
    stages.LAB.mkdir(exist_ok=True,parents=True)
    args.output.mkdir(exist_ok=True,parents=True)
    for i,seed in enumerate(args.seeds):
        for arm in args.arms[i:]+args.arms[:i]:
            evaluate(args.jar,args.output,seed,arm,args.port)
