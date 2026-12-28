"""Confirm individual escape, hunt and injury records survive a real save and reload."""
from ecology_population import fields,require
from stage_grass import spawn,pen


def read(bench,tag):
    row,=[fields(s) for s in bench.query(f'execute as @e[tag={tag}] run jepa inspect') if s.startswith('id=')]
    keys='lineage species memory_mode hunger fatigue places escapes refuge_uses hunts learned_hurts safe_visits damage consumed bites goal'.split()
    return {k:row[k] for k in keys if k in row}


def run(bench):
    bench.query('jepa memory adaptive','gamerule minecraft:mob_griefing false',
                pen(-28),spawn('fox',-28,'hunter'),spawn('chicken',-28,'prey','NoAI:1b,',1),
                'execute as @e[tag=hunter] run jepa needs 90 0',
                'fill -13 189 -2 13 195 2 stone hollow',
                spawn('sheep',-6,'runner'),spawn('wolf',-10,'wolf','NoAI:1b,'),
                'execute as @e[tag=runner] run jepa needs 0 0',
                pen(28),spawn('pig',28,'injured'),'execute as @e[tag=injured] run jepa needs 0 0')
    bench.sprint(14)
    require(read(bench,'runner')['goal']=='flee','visible predator')
    bench.query('damage @e[tag=injured,limit=1] 1 minecraft:generic')
    bench.sprint(100)
    saved={tag:read(bench,tag) for tag in ('hunter','runner','injured')}
    require(saved['hunter']['hunts']=='1' and int(saved['hunter']['bites'])>0,saved)
    require(saved['runner']['escapes']=='1' and saved['runner']['damage']=='0',saved)
    require(saved['injured']['learned_hurts']=='1',saved)
    require(all(a['places']=='1' and a['memory_mode']=='adaptive' for a in saved.values()),saved)
    return saved


def verify_restart(bench,saved):
    loaded={tag:read(bench,tag) for tag in saved}
    for tag,row in loaded.items():
        require(row['lineage']==saved[tag]['lineage'] and row['places']=='1'
                and row['memory_mode']=='adaptive' and row['escapes']==row['hunts']=='0',row)
    bench.query('tp @e[tag=runner] -5.5 190 0.5 90 0',
                'execute as @e[tag=runner] run jepa needs 0 0')
    bench.sprint(14)
    repeat=read(bench,'runner')
    require(int(repeat['refuge_uses'])>0 and repeat['goal']=='flee',repeat)
    bench.query('jepa memory off')
    off={tag:read(bench,tag) for tag in saved}
    require(all(r['memory_mode']=='off' and r['places']=='0' for r in off.values()),off)
    bench.query('jepa memory adaptive')
    restored={tag:read(bench,tag) for tag in saved}
    require(all(r['places']=='1' for r in restored.values()),restored)
    return dict(loaded=loaded,repeat=repeat,off=off,restored=restored)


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
    stages.run('experience',args.jar,630901,args.output,'model',args.port)
