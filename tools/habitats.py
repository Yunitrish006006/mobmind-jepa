"""Six-species JEP2 sessions with separate natural, arena and damage controls."""
import argparse
from contextlib import redirect_stdout
import random
import struct
import sys
from uuid import UUID, uuid5, NAMESPACE_OID

if __package__:
    from . import capture_species as cap, species_dataset as old
else:
    import capture_species as cap, species_dataset as old

BUILD = old.BUILD
SPLITS = dict(train=[38101,38102,38103], valid=[38104,38105], test=[38106,38107])
RESERVED = 38108
SEEDS = [s for group in SPLITS.values() for s in group]
TERRAINS = ('meadow', 'terrace', 'brook')
CONDITIONS = ('explore', 'food', 'hazard', 'pulse')
SCENES = ['wild'] + [t+'-'+c for t in TERRAINS for c in CONDITIONS]
FOOD = dict(cow='grass_block', villager='hay_block', slime='moss_block',
            bat='oak_leaves[persistent=true]')
RUNTIME = ('jepa/active.bin','mods/nano.jar','mods/fabric-api.jar','server.jar')
STEP = 40
TICKS = 320


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def plan(seed, scene):
    require(seed in SEEDS and scene in SCENES, 'unexpected seed or scene')
    terrain, _, condition = scene.partition('-')
    # A matched layout and pose within a terrain. Each world has new identities.
    actors = {}
    for i, name in enumerate(cap.SOURCES.values()):
        rng = random.Random(f'{seed}-{terrain}-{name}')
        x, z = (i%3-1)*24, (i//3*2-1)*13
        offset = rng.randint(-3,3)
        actors[name] = dict(id=str(uuid5(NAMESPACE_OID,f'jepa-08/{seed}/{name}')),
            x=x,z=z,dx=offset, yaw=rng.randrange(-175,176), side=rng.choice([-1,1]),
            wall=rng.randint(-3,3),height=rng.randint(2,4),
            hunger=85 if condition=='food' else 0)
    return actors


def terrain_commands(terrain, a):
    x,z=a['x'],a['z']
    yield f'fill {x-10} 299 {z-10} {x+10} 309 {z+10} stone hollow'
    if terrain == 'terrace':
        w=x+a['wall']
        yield f"fill {w-2} 300 {z} {w+2} {299+a['height']} {z} oak_planks"
        yield f'fill {x-7} 300 {z+3} {x+7} 300 {z+4} stone'
        yield f'fill {x-6} 300 {z+5} {x+6} 301 {z+6} stone'
    if terrain == 'brook':
        w=x+a['wall']
        yield f'fill {x-8} 299 {z} {x+8} 299 {z+2} water'
        yield f'fill {w-1} 299 {z} {w+1} 299 {z+2} oak_planks'
        for dx in (-5,5):
            yield f"fill {x+dx} 300 {z+4} {x+dx} {299+a['height']} {z+4} oak_log"


def spawn(seed, scene):
    terrain, _, condition = scene.partition('-')
    for name,a in plan(seed, scene).items():
        x,z=a['x'],a['z']
        wild=terrain=='wild'
        if not wild:
            yield from terrain_commands(terrain,a)
        if condition=='food':
            fx,fz=x+6*a['side'],z-2
            if name in FOOD:
                y=300 if name in ('bat','slime') else 299
                yield f'fill {fx-1} {y} {fz-1} {fx+1} {y} {fz+1} {FOOD[name]}'
            else:
                prey='sheep' if name=='wolf' else 'villager'
                yield f'summon {prey} {fx+.5} 300 {fz+.5} {{NoAI:1b,PersistenceRequired:1b}}'
        words=','.join(map(str,struct.unpack('>4i',UUID(a['id']).bytes)))
        extra={'slime':',Size:2','bat':',BatFlags:0b,NoGravity:1b'}.get(name,'')
        tag=f'{{UUID:[I;{words}],PersistenceRequired:1b,Rotation:[{a["yaw"]}f,0f],Tags:["jepa_nano"]{extra}}}'
        y=2 if name=='bat' else 0
        if wild:
            yield (f'execute positioned {x+.5} 0 {z+.5} positioned over motion_blocking '
                   f'run summon {name} ~ ~{y} ~ {tag}')
        else:
            yield f'summon {name} {x+a["dx"]+.5} {300+y} {z-4.5} {tag}'
        yield f'execute as {a["id"]} run jepa needs {a["hunger"]} 0'


def intervene(seed, scene, elapsed):
    for a in plan(seed,scene).values():
        if scene.endswith('-pulse') and elapsed<TICKS:
            yield f'damage {a["id"]} 0.1 minecraft:generic'
        elif scene.endswith('-hazard') and elapsed in (STEP,2*STEP):
            # Native contact, no /damage. Remove the patch before repeated hits can kill.
            x,z=a['x'],a['z']
            material='magma_block' if elapsed==STEP else 'stone'
            yield f'fill {x-7} 299 {z-8} {x+7} 299 {z-1} {material}'


def check(lines, seed, scene, initial):
    cap.require_line(lines,'There are 0 of a max of')
    actors=[cap.fields(line) for line in lines if '[JEPA] id=' in line]
    expected=plan(seed,scene)
    seen={a['species'] for a in actors}
    require(len(actors)==len(seen) and seen<=set(expected), 'actor coverage')
    lost=sorted(set(expected)-seen)
    if lost:
        # Wild always runs first in an empty TEST world. Only counted deaths explain loss.
        reports=[cap.fields(line) for line in lines if '[JEPA] mode=' in line]
        require(scene=='wild' and not initial and len(reports)==1 and
                all(reports[0].get(k)==v for k,v in dict(mode='TEST',chance='0%',pending='0',
                    deaths=str(len(lost)),queued='0',reborn='0').items()), 'unaccounted loss')
    for a in actors:
        cfg=expected[a['species']]
        require(a['lineage']==cfg['id'] and a['manual']=='true' and float(a['hp'])>0,
                f'wrong subject {scene} {a}')
        if initial:
            require(float(a['hunger'])==cfg['hunger'] and float(a['fatigue'])==0 and a['damage']=='0',
                    f'unmatched needs {a}')


    return lost


def run(c, seed):
    cap.batch(c,'whitelist on','gamerule minecraft:spawn_mobs false','forceload add -48 -48 47 47')
    for _ in range(50):
        cap.sprint(c,100)
        pos=' '.join(f'if loaded {x} 300 {z}' for x in (-35,35) for z in (-24,24))
        if any('habitat_ready' in l for l in cap.batch(c,f'execute {pos} run say habitat_ready')):
            break
    else:
        raise RuntimeError('habitat not loaded')
    cap.batch(c,'tick freeze','gamerule minecraft:random_tick_speed 0')
    data=c.lab/'jepa/data'
    for scene in SCENES:
        print('start',seed,scene,flush=True)
        cap.batch(c,'jepa clear','kill @e[type=!player]','time set midnight')
        cap.sprint(c,24)
        cap.batch(c,'kill @e[type=item]', *spawn(seed,scene))
        check(cap.batch(c,'list','jepa inspect'),seed,scene,True)
        before=set(data.glob('*.jep'))
        cap.require_line(cap.batch(c,'jepa collect start'),'[JEPA] collect start ')
        origin=old.game_time(c)
        for elapsed in range(STEP,TICKS+1,STEP):
            cap.sprint(c,STEP-1)
            require(old.game_time(c)-origin==elapsed, f'incorrect clock {scene}')
            commands=list(intervene(seed,scene,elapsed))
            if commands:
                cap.batch(c,*commands)
        lines=cap.batch(c,'jepa collect stop','list','jepa inspect','jepa rebirth')
        cap.require_line(lines,'[JEPA] collect stop ')
        check(lines,seed,scene,False)
        added=set(data.glob('*.jep'))-before
        require(len(added)==1,'unexpected recording count')
        added.pop().rename(data/f'{scene}.jep')


def capture(seed, port):
    require(seed in SEEDS and 1<=port<=65535,'seed or port')
    c,lab=cap.prepare_lab()
    print('Lab',lab,flush=True)
    old.write(lab/'jepa/settings.json',old.SETTINGS)
    c.proc=None
    try:
        c.launch(seed,port)
        run(c,seed)
    finally:
        if c.proc is not None and c.proc.poll() is None:
            c.stop()
        elif hasattr(c,'log'):
            c.log.close()
    return lab


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('seed',choices=SEEDS,type=int)
    p.add_argument('--port',type=int,default=25571)
    args=p.parse_args()
    with redirect_stdout(sys.stderr):
        lab=capture(args.seed,args.port)
    print(lab)
