"""Isolated, paired six-species motivation trials. No training or changes to the live server."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import struct
import subprocess
import tempfile
from threading import Timer
from uuid import UUID, NAMESPACE_URL, uuid5
import zipfile

from navigation_test import query
from scale_test import Bench, ROOT, prepare

SPECIES = ('villager', 'cow', 'wolf', 'zombie', 'slime', 'bat')
FOOD = dict(villager='hay_block', cow='grass_block', slime='moss_block', bat='oak_leaves[persistent=true]')
PREDATOR = dict(villager='zombie', cow='wolf')
PREY = dict(wolf='cow', zombie='villager')
WALKERS = SPECIES[:4]
GROUPS = dict(rest=SPECIES, contact=FOOD, forage=FOOD, flee=PREDATOR, hidden=PREDATOR,
              hunt=PREY, flat=WALKERS, pillar=WALKERS)
CASES = [(task, kind) for task, kinds in GROUPS.items() for kind in kinds]
LIMIT = dict(rest=45, contact=45, forage=120, flee=30, hidden=5, hunt=80, flat=240, pillar=240)
CHALLENGE = {'forage':'search', 'hunt':'occluded'}
LIMIT.update(search=240, occluded=240)
ARMS = ('rules', 'model')
TICKS = max(LIMIT.values())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def matrix(seed, challenge):
    # Reuse each subject's baseline lane, identity, facing, needs and RNG seed.
    rows=[]
    for i,(task,_) in enumerate(CASES):
        if challenge and task not in CHALLENGE:
            continue
        c=case(seed,i)
        if challenge:
            c['task']=CHALLENGE[task]
        rows.append(c)
    return rows


def hunt_probes(seed):
    # Reuse empty lanes with the normal subject and fixture distance. The
    # server probe separately checks that each managed prey stays frozen.
    rows=[]
    for layout, yaw in (('left',-30),('right',30),('offset',0),('sealed',0)):
        for kind, target in PREY.items():
            c=case(seed,len(rows))
            c.update(task='occluded', species=kind, hunger=95, fatigue=0, layout=layout, yaw=yaw,
                     other=target, otherId=str(uuid5(NAMESPACE_URL,f'mobmind/083/{seed}/{c["lane"]}/fixture')))
            rows.append(c)
    return rows


def case(seed, lane):
    task, kind = CASES[lane]
    x, z = (lane % 7 - 3)*32, (lane // 7)*32-48
    target = PREY[kind] if task=='hunt' else PREDATOR[kind] if task in ('flee','hidden') else ''
    hunger = 95 if task in ('forage','contact','hunt') else 0
    def identity(role):
        return str(uuid5(NAMESPACE_URL, f'mobmind/078/{seed}/{lane}/{role}'))
    return dict(task=task, species=kind, lane=lane, x=x, z=z, id=identity('subject'),
                other=target, otherId=identity('fixture') if target else '',
                hunger=hunger, fatigue=95 if task=='rest' else 0)


def summon(c, fixture=False):
    kind = c['other'] if fixture else c['species']
    parts = struct.unpack('>4i', UUID(c['otherId'] if fixture else c['id']).bytes)
    tags = ['jepa_nano', 'lane_'+str(c['lane']), 'fixture' if fixture else 'subject']
    if not fixture and c['task'] in ('flat','pillar'):
        tags.append('travel')
    if not fixture and c['task'] in ('hunt','occluded'):
        tags.append('hunt')
    extra = dict(bat=',BatFlags:0b,NoGravity:1b', slime=',Size:1', zombie=',IsBaby:0b').get(kind,'')
    return (f'summon {kind} {c["x"]+.5} 190 {c["z"]+.5+3*fixture} '
            f'{{UUID:[I;{",".join(map(str,parts))}],Tags:{json.dumps(tags)},PersistenceRequired:1b,'
            f'OnGround:1b,Rotation:[{180 if fixture else c.get("yaw",0)}f,0f]{extra}}}')


def blocks(c):
    x, z, task, kind = c['x'], c['z'], c['task'], c['species']
    yield f'fill {x-6} 189 {z-9} {x+6} 199 {z+9} stone hollow'
    if task=='contact':
        if kind=='bat':
            yield f'setblock {x} 189 {z} dirt'
            yield f'setblock {x} 190 {z} dandelion'
        else:
            yield f'setblock {x} 189 {z} {FOOD[kind]}'
    elif task in ('forage','search'):
        direction = 1 if task=='forage' else -1
        if kind in ('slime','bat'):
            front = z + 3*direction
            yield f'fill {x-1} 190 {front} {x+1} 190 {front} {FOOD[kind]}'
        else:
            lo, hi = sorted((z+2*direction,z+5*direction))
            yield f'fill {x-2} 189 {lo} {x+2} 189 {hi} {FOOD[kind]}'
    elif task=='occluded':
        layout=c.get('layout')
        if layout=='sealed':
            yield f'fill {x-5} 190 {z+1} {x+5} 198 {z+1} stone'
        else:
            yield f'fill {x} 190 {z+1} {x} 193 {z+1} stone'
            if layout=='offset':
                yield f'fill {x-1} 190 {z+1} {x-1} 193 {z+2} stone'
    elif task=='pillar':
        yield f'fill {x} 190 {z+2} {x} 193 {z+2} stone'
    elif task=='hidden':
        yield f'fill {x-5} 190 {z+1} {x+5} 194 {z+1} stone'


def install(lab):
    classes = lab/'probe'
    cp = f"{lab}/mods/nano.jar:{ROOT}/build/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*"
    subprocess.run([ROOT/'tools/jdk/bin/javac','--release','25','-proc:none','-cp',cp,
                    '-d',classes,ROOT/'tests/behavior/BehaviorProbe.java'], check=True)
    with zipfile.ZipFile(lab/'mods/behavior.jar','w') as jar:
        jar.writestr('fabric.mod.json',json.dumps(dict(schemaVersion=1, id='behavior_probe',
            version='1.0.0', environment='server',entrypoints={'server':['nano.BehaviorProbe']})))
        for path in classes.rglob('*.class'):
            jar.write(path, str(path.relative_to(classes)))


def checked(b, commands):
    b.send(*commands,'say fixture_done')
    for line in b.proc.stdout:
        b.log.write(line)
        if 'fixture_done' in line:
            return
        if re.search(r'ERROR|Unknown|Incorrect|Invalid|not loaded|Failed|No entity was found|joined the game',line):
            raise RuntimeError(line)
    raise RuntimeError('Server exited during fixture setup')


def warmup(b):
    b.wait('Done (')
    b.batch('tick freeze','gamerule minecraft:spawn_mobs false','gamerule minecraft:random_tick_speed 0',
            'forceload add -112 -80 111 79','time set midnight','jepa mode full','jepa rebirth chance 0',
            'jepa memory off','jepa performance full','jepa performance workers 0',
            'jepa performance navigation off','jepa performance spatial off')
    b.expected.update(profile='FULL',workers='0',navigation='off',spatial='off')
    b.sprint(850)
    b.batch('kill @e[type=!player]')
    b.sprint(25)


def arena(b, seed, challenge):
    cases = matrix(seed, challenge)
    checked(b,[cmd for c in cases for cmd in blocks(c)])
    b.sprint(20)
    return cases


def reset(b):
    # Discard test actors first. Killing large slimes can leave offspring.
    b.batch('jepa clear','kill @e[type=!player]')
    b.sprint(25)
    b.batch('kill @e[type=item]','time set midnight')
    b.stats(0)


def trial(b, lab, cases, arm, destination):
    for c in cases:
        cmds = [summon(c),f'execute as {c["id"]} run jepa needs {c["hunger"]} {c["fatigue"]}']
        if c['other']:
            cmds.append(summon(c,True))
        checked(b,cmds)
    before = b.stats(len(cases)+sum(bool(c['other']) for c in cases))
    query(b, 'behaviorprobe '+arm, f'Behavior started {len(cases)} {arm}')
    t0=b.game_time()
    b.sprint(TICKS-1)
    require(b.game_time()-t0==TICKS, 'inconsistent clock')
    query(b,'behaviorprobe end',f'Behavior saved {len(cases)}')
    (lab/'behavior.json').replace(destination)
    stats = query(b,'jepa stats','[JEPA] stats ')
    fields = dict(re.findall(r'(\w+)=(\S+)',stats))
    require(fields['model']==before['model'] and fields['rows']==before['rows']=='0', 'model or recording changed')
    predictions = int(fields['predictions'])-int(before['predictions'])
    require(predictions>0 if arm=='model' else predictions==0, 'model control failed')
    return predictions, before, fields


def run_world(b, lab, seed, challenge):
    warmup(b)
    cases = arena(b, seed, challenge)
    order = ARMS if seed % 2 else ARMS[::-1]
    counters = {}
    for arm in order:
        reset(b)
        counters[arm], _, _ = trial(b,lab,cases,arm,lab/f'{arm}.json')
        print(seed,arm,'predictions',counters[arm],flush=True)
    return counters


@contextmanager
def world(root, jar, seed, port, food_search=None, hunt_search=None):
    lab=root/str(seed)
    lab.mkdir()
    prepare(lab,jar)
    install(lab)
    props=lab/'server.properties'
    settings=dict(line.split('=',1) for line in props.read_text().splitlines())
    settings.update({'level-seed':seed,'server-ip':'127.0.0.1','server-port':port,
                     'white-list':'true','difficulty':'normal'})
    props.write_text(''.join(f'{k}={v}\n' for k,v in settings.items()))
    command=[ROOT/'tools/jdk/bin/java','-Xms1G','-Xmx3G','-XX:ActiveProcessorCount=2']
    if food_search in ('on','off'):
        command.append('-Djepa.foodSearch='+food_search)
    if hunt_search in ('on','off'):
        command.append('-Djepa.huntSearch='+hunt_search)
    if (lab/'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar','fabric-server-launch.jar','nogui'])
    with (lab/'server.log').open('w', buffering=1) as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        b=Bench(proc,log)
        timer=Timer(480,proc.kill)
        timer.start()
        try:
            yield b, lab
        finally:
            try:
                if proc.poll() is None:
                    b.send('stop')
                out,_=proc.communicate(timeout=40)
            except (BrokenPipeError,subprocess.TimeoutExpired):
                proc.kill()
                out,_=proc.communicate()
            finally:
                timer.cancel()
            log.write(out)
    require(proc.returncode==0, 'server failed to shut down')


def launch(root, jar, seed, port, challenge=False):
    with world(root, jar, seed, port) as (b, lab):
        counters=run_world(b,lab,seed,challenge)
    hashes = {name:hashlib.sha256((lab/path).read_bytes()).hexdigest()
              for name,path in [('model','jepa/active.bin'),('jar','mods/nano.jar')]}
    (lab/'run.json').write_text(json.dumps(dict(seed=seed,challenge=challenge,sha256=hashes,predictions=counters)))


def check_rotation(case, start):
    rotation=start.get('rotation') or {}
    require(rotation.get('yaw')==case.get('yaw',0) and rotation.get('pitch')==0,
            'wrong subject rotation')
    if case['other']:
        require(rotation.get('fixtureYaw') in (180,-180) and rotation.get('fixturePitch')==0,
                'wrong fixture rotation')


def score(c, raw, arm):
    """Check experimental controls until outcome. Keep genuine AI misses in the denominator."""
    task=c['task']
    for k in ('id','species','other','otherId'):
        require(raw[k]==c[k], f'wrong {k}')
    require(raw['lineage']==c['id'], 'changed identity')
    samples=raw['samples']
    start=samples[0]
    # Older recordings lack rotation. Viewpoint probes always need direct evidence.
    if 'layout' in c or 'rotation' in start:
        check_rotation(c,start)
    require([s['tick'] for s in samples]==list(range(TICKS+1)), 'incomplete observation')
    require((start['x'],start['y'],start['z'])==(c['x']+.5,190,c['z']+.5), 'wrong spawn')
    require((start['hunger'],start['fatigue'])==(120*c['hunger'],120*c['fatigue']), 'wrong needs')
    require(not any(start[k] for k in ('scans','changed','hits','bites','eating','resting')), 'stale actor')
    first=None
    seen=intent=None
    success=False
    allowed = dict(rest={'REST'},contact={'EAT'},forage={'SEARCH','FORAGE','EAT'},hunt={'SEARCH','PURSUE'},
                   search={'SEARCH','FORAGE','EAT'},occluded={'SEARCH','PURSUE'},
                   flee={'FLEE'},hidden={'EXPLORE'},flat={'TRAVEL'},pillar={'TRAVEL'})[task]
    for s in samples[:LIMIT[task]+1]:
        t=s['tick']
        require(s['managed'] and not s['unsafe'] and s['hp']==start['hp']>0, 'subject compromised')
        require(not s['nativeSkill'] and s['seen'] in ('none', c['other']), 'unexpected skill or stimulus')
        require(c['hunger'] or s['hunger']<5400, 'competing hunger')
        require(c['fatigue'] or s['fatigue']<7200, 'competing fatigue')
        require(arm=='model' or s['changed']==0, 'model influenced rules')
        if c['other']:
            require(s['targetFrozen'] and start['targetHealth']>0, 'uncontrolled fixture')
            if task not in ('hunt','occluded') or not s['hits']:
                require(s['targetShift']<1e-8 and s['targetHealth']==start['targetHealth'], 'target moved or hurt')
        if not s['scans']:
            continue
        if first is None:
            require(c['species']=='bat' or task in ('flat','pillar') or samples[t-1]['ground'],
                    'ground not established before first decision')
            first=s
            if task in ('search','occluded'):
                require(not s['foodSeen'] and s['seen']=='none','target initially visible')
        if seen is None and (s['foodSeen'] or s['seen']==c['other']!=''):
            seen=t
        goal=s['goal']
        if goal not in allowed:
            # Choosing the wrong response to a valid stimulus is a real miss.
            break
        if task=='rest':
            intent=intent or t
            success=s['resting']>0 and s['fatigue']<start['fatigue']
        elif task in ('contact','forage','search'):
            if task=='contact' or (goal=='FORAGE' and s['foodSeen']) or (task=='search' and goal=='EAT'):
                intent=intent or t
            success=bool(intent and goal=='EAT' and s['eating']>0 and s['hunger']<start['hunger'])
        elif task in ('hunt','occluded'):
            if goal=='PURSUE' and seen:
                intent=intent or t
            success=bool(intent and goal=='PURSUE' and s['hits'] and s['bites']
                         and s['targetHealth']<start['targetHealth'] and s['hunger']<start['hunger'])
        elif task=='hidden':
            success=seen is None
            break
        elif task=='flee':
            if first['seen']==c['other']:
                intent=intent or t
            success=bool(intent and start['z']-s['z']>=1)
        else:
            intent=intent or t
            distance=math.dist((s['x'],s['y'],s['z']),(start['x'],190,start['z']+7))
            success=(distance<=1 and s['route']=='ACTIVE'
                     and (t==TICKS or samples[t+1]['route']=='ARRIVED'))
        if success:
            break
    require(first is not None, 'no managed decision')
    outcome = 'success' if success else 'changed_goal' if goal not in allowed else 'timeout'
    if task=='hidden' and not success:
        outcome='false_alarm'
    return dict(success=success, outcome=outcome, first_tick=first['tick'], first_goal=first['goal'], first_motion=first['motion'],
                seen_tick=seen, intent_tick=intent, end_tick=t, end_goal=s['goal'], changes=s['changed'],
                moved=round(math.hypot(s['x']-start['x'],s['z']-start['z']),4),
                hunger_delta=s['hunger']-start['hunger'], fatigue_delta=s['fatigue']-start['fatigue'],
                target_damage=start['targetHealth']-s['targetHealth'], hits=s['hits'], bites=s['bites'],
                eat_ticks=s['eating'], rest_ticks=s['resting'])


def scored_pairs(data, seed, challenge, arms=ARMS, cases=None):
    require(set(data)==set(arms), 'incomplete arm matrix')
    if cases is None:
        cases=matrix(seed,challenge)
    for rows in data.values():
        require(set(rows)=={str(c['lane']) for c in cases}, 'incomplete lane matrix')
    for c in cases:
        lane=c['lane']
        pair=dict(seed=seed,**c)
        initial=None
        for arm in arms:
            raw=data[arm][str(lane)]
            try:
                pair[arm]=score(c,raw,'rules' if arm=='rules' else 'model')
                start=raw['samples'][0]
                require(initial is None or start==initial, 'mismatched starts')
                initial=start
            except ValueError as ex:
                raise ValueError(f'{seed}/{arm}/{c["task"]}/{c["species"]}: {ex}') from ex
        yield pair


def report(root, seeds, challenge=False):
    require(len(seeds)==len(set(seeds)) and seeds, 'expected distinct worlds')
    tasks=list(CHALLENGE.values()) if challenge else list(GROUPS)
    result=dict(seeds=seeds, profile='FULL', workers=0, memory='off', local_steering='off',
                ticks=TICKS, deadlines={task:LIMIT[task] for task in tasks}, runs=[], pairs=[])
    for seed in seeds:
        folder=root/str(seed)
        run=json.loads((folder/'run.json').read_text())
        require(run.get('challenge',False)==challenge, 'wrong suite')
        require(run['seed']==seed and run['predictions']['rules']==0 and run['predictions']['model']>0,
                'invalid model control')
        require(list(run['predictions'])==list(ARMS if seed%2 else ARMS[::-1]), 'unexpected arm order')
        for name,path in [('model','jepa/active.bin'),('jar','mods/nano.jar')]:
            require(hashlib.sha256((folder/path).read_bytes()).hexdigest()==run['sha256'][name],
                    f'changed {name} in trial {seed}')
        require(result.setdefault('sha256',run['sha256'])==run['sha256'],'different models or builds')
        result['runs'].append(dict(seed=seed,order=list(run['predictions']),predictions=run['predictions']))
        data={arm:json.loads((folder/f'{arm}.json').read_text()) for arm in ARMS}
        result['pairs'].extend(scored_pairs(data,seed,challenge))
    result['summary']={}
    for task in tasks:
        cases=[p for p in result['pairs'] if p['task']==task]
        totals=dict(count=len(cases))
        for arm in ARMS:
            completed=[p[arm]['end_tick'] for p in cases if p[arm]['success']]
            totals[arm]=dict(success=len(completed),median_tick=median(completed) if completed else None,
                             changes=sum(p[arm]['changes'] for p in cases))
        totals['matched_success_ticks']=sum(p['rules']['success'] and p['model']['success']
                                            and p['rules']['end_tick']==p['model']['end_tick'] for p in cases)
        totals['model_only']=sum(p['model']['success'] and not p['rules']['success'] for p in cases)
        totals['rules_only']=sum(p['rules']['success'] and not p['model']['success'] for p in cases)
        result['summary'][task]=totals
        print(task,totals)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds',type=int,nargs='+',default=[7801,7802,7803])
    parser.add_argument('--port',type=int,default=25584)
    parser.add_argument('--challenge',action='store_true',help='food behind subject or prey behind a pillar')
    parser.add_argument('--jar',type=Path,default=ROOT/'build/nano.jar')
    parser.add_argument('--report',type=Path,help='recheck the raw trials from a previous suite')
    args=parser.parse_args()
    if len(set(args.seeds))!=len(args.seeds) or any(not 0<s<2**63-32 for s in args.seeds):
        parser.error('choose distinct positive seeds')
    if args.report:
        root=args.report.resolve()
    else:
        root=Path(tempfile.mkdtemp(prefix='behavior-',dir=ROOT/'build'))
        print(root,flush=True)
        for seed in args.seeds:
            launch(root,args.jar,seed,args.port,args.challenge)
    evidence=report(root,args.seeds,args.challenge)
    (root/'summary.json').write_text(json.dumps(evidence,indent=2)+'\n')


if __name__=='__main__':
    main()
