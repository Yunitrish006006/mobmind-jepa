"""Paired, test-only wolf skill trials in a fresh loopback world. No model fitting."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from scale_test import Bench, PORT, ROOT, SEED, prepare

BUILD = ROOT/'build'
JDK = ROOT/'tools/jdk/bin'
SCENES = ('open', 'owner_blocked', 'mate_blocked', 'damage')
POLICIES = ('rule', 'model', 'breed')
VERSION = 1797769274401
MODEL_SHA = '39c0ea1a1c60e2db4382bbc524f6cfc5132fef50fd9a9bae9dac173b7e65c4f8'
TRIAL = '@e[tag=trial,limit=1]'


def install(lab):
    classes = lab/'classes'
    mixin = next((lab/'libraries/net/fabricmc/sponge-mixin').rglob('*.jar'))
    loader = next((lab/'libraries/net/fabricmc/fabric-loader').rglob('*.jar'))
    cp = f'{lab}/mods/nano.jar:{BUILD}/cp/*:{mixin}:{loader}'
    subprocess.run([JDK/'javac', '--release', '25', '-proc:none', '-cp', cp, '-d', classes,
                    *sorted((ROOT/'tests').glob('SkillTrial*.java'))], check=True)
    with zipfile.ZipFile(lab/'mods/skill-trial.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(schemaVersion=1, id='skill_trial',
                     version='1.1.0', environment='server', mixins=['trial.mixins.json'])))
        jar.writestr('trial.mixins.json', json.dumps(dict(required=True, package='fixture.mixin',
                     compatibilityLevel='JAVA_21',
                     mixins=['SkillTrialMixin', 'SkillTrialNano', 'SkillTrialPartner'], injectors=dict(defaultRequire=1))))
        for path in classes.rglob('*.class'):
            jar.write(path, str(path.relative_to(classes)))


def inspect(b):
    b.send('jepa inspect', 'say check_done')
    state = {}
    for line in b.proc.stdout:
        b.log.write(line)
        if '[JEPA] id=' in line and ' trial_tick=' in line:
            state = dict(re.findall(r'(\w+)=(\S+)', line))
        if 'check_done' in line:
            break
    if state.get('legal') != 'FOLLOW_OWNER,BREED':
        raise RuntimeError(f'Both native options required, got {state}')
    return state



def choice(policy, state):
    expected_calls = 2 if policy == 'model' else 0
    if int(state['model_calls']) != expected_calls or int(state['trial_version']) != (VERSION if expected_calls else 0):
        raise RuntimeError(f'Unexpected skill inference for {policy}: {state}')
    if policy == 'runtime':
        follow, breed = float(state['wolf_follow']), float(state['wolf_breed'])
        if int(state['wolf_calls'])!=2 or not all(map(math.isfinite,(follow,breed))):
            raise RuntimeError('Missing production skill scores')
        return 'BREED' if breed > follow else 'FOLLOW_OWNER'
    if policy == 'rule':
        return 'FOLLOW_OWNER'
    if policy == 'breed':
        return 'BREED'
    for goal in ('follow', 'breed'):
        if not (0 <= float(state[goal+'_space']) <= 1 and 0 <= float(state[goal+'_risk']) <= 1
                and math.isfinite(float(state[goal+'_utility']))):
            raise RuntimeError(f'Invalid prediction: {state}')
    return 'BREED' if float(state['breed_utility']) > float(state['follow_utility']) else 'FOLLOW_OWNER'


def check_pair(rows):
    if sorted(r['policy'] for r in rows) != sorted(POLICIES):
        raise RuntimeError('Missing or duplicate arm')
    if not all(r['grounded'] for r in rows):
        raise RuntimeError(f'Unsettled start: {rows}')
    for key in ('lineage', 'side', 'scene', 'legal', 'start_tick', 'observation', 'follow_turn', 'breed_turn'):
        if any(r[key] != rows[0][key] for r in rows):
            raise RuntimeError(f'Mismatched {key}: {rows}')


def episode(b, index, scene, policy, side, seed, settle=True, face_owner=False):
    b.batch('kill @e[type=!player]', 'fill -16 190 -10 16 195 10 air',
            'fill -18 189 -18 18 189 18 stone')
    b.sprint(25)
    x, z = 11*side, 5*side
    if scene == 'owner_blocked':
        b.batch(f'fill {x-3} 189 -3 {x+3} 194 3 glass hollow')
    if scene == 'mate_blocked':
        b.batch(f'fill -3 189 {z-3} 3 194 {z+3} glass hollow')
    # An armor stand supplies a living owner UUID. A stationary in-love mate
    # cannot start a second BreedGoal, so a birth tests only the selected task.
    owner = f'[I;{seed},8,{index},1]'
    yaw = 0 if side == 1 else 180
    wolf = f'OnGround:1b,PersistenceRequired:1b,InLove:500,Owner:{owner},Rotation:[{yaw}f,0f]'
    subject=wolf.replace(f'Rotation:[{yaw}f',f'Rotation:[{-90*side}f') if face_owner else wolf
    # OnGround alone is cleared by the first physics update at zero velocity.
    # Let the initial reset tick collide with the pad before the first auction.
    motion = 'Motion:[0d,-0.08d,0d],' if settle else ''
    b.batch(f'summon armor_stand {x+.5} 190 0.5 {{UUID:{owner}}}',
            f'summon wolf 0.5 190 {z+.5} {{{wolf},NoAI:1b,UUID:[I;{seed},8,{index},2]}}',
            f'summon wolf 0.5 190 0.5 {{{motion}{subject},Tags:["trial","{policy}"],UUID:[I;{seed},8,{index},3]}}')
    # Observe the first choice before the next five-tick wolf decision. A
    # path can already end on that decision and must count as an outcome.
    b.sprint(3)
    before = inspect(b)
    expected = choice(policy, before)
    if (before['selected'] != expected or before['goal'] != expected.lower()
            or before['driver'] != 'native' or before['reason'] != 'active'
            or int(before['skill_ticks']) < 1):
        raise RuntimeError(f'Failed to start {expected}: {before}')
    delay = None
    if scene == 'damage':
        b.batch(f'damage {TRIAL} 1 minecraft:generic')
        b.sprint(1)
        after = inspect(b)
        delay = int(after['end_tick']) - int(before['trial_tick'])
        if (after['damage'] != '1' or after['goal'] != 'flee' or after['driver'] != 'jepa'
                or after['reason'] != 'flee' or delay != 1):
            raise RuntimeError(f'Damage did not preempt on the next tick: {before} -> {after}')
    else:
        b.sprint(147)
        after = inspect(b)
    if (after['model_calls'] != before['model_calls'] or after['selected'] != before['selected']
            or after['lineage'] != before['lineage']):
        raise RuntimeError(f'First choice was not preserved: {before} -> {after}')
    reason = after['reason']
    if reason == 'active':
        reason = 'timeout'
    end = int(after['end_tick']) or int(after['trial_tick'])
    row = dict(scene=scene, side=side, policy=policy, lineage=before['lineage'], legal=before['legal'].split(','),
               selected=before['selected'], success=after['success'] == 'true', reason=reason,
               ticks=end-int(before['start_tick']), damage_to_flee_ticks=delay)
    for key in ('start_tick', 'observation', 'parity', 'model_calls', 'trial_version'):
        row[key] = int(before[key])
    row['grounded'] = before['grounded'] == 'true'
    row['first_path'] = int(after['first_path'])
    row['path_done'] = after['path_done'] == 'true'
    for goal in ('follow', 'breed'):
        row[goal+'_turn'] = float(before[goal+'_turn'])
        if policy == 'model':
            for field in ('space','risk','utility'):
                key = goal+'_'+field
                row[key] = float(before[key])
    if policy == 'runtime':
        final_calls=int(after['end_calls'] if int(after['end_tick']) else after['wolf_calls'])
        if final_calls!=2 or int(after['puppies'])>1:
            raise RuntimeError('Repeated scoring or duplicate birth')
        row.update(end_calls=final_calls, puppies=int(after['puppies']), runtime_calls=int(before['wolf_calls']), follow_utility=float(before['wolf_follow']),
                   breed_utility=float(before['wolf_breed']))
        if not row['grounded']:
            raise RuntimeError('unsettled runtime trial')
    print(row, flush=True)
    return row


def active_pair(b, seed):
    """Both parents use production AI. No trial hooks alter either decision."""
    b.batch('kill @e[type=!player]', 'fill -16 190 -10 16 195 10 air')
    b.sprint(25)
    owner=f'[I;{seed},9,0,1]'
    b.batch(f'summon armor_stand 3.5 190 0.5 {{UUID:{owner}}}',
            *(f'summon wolf 0.5 190 {z+.5} {{OnGround:1b,Motion:[0d,-0.08d,0d],'
              f'PersistenceRequired:1b,InLove:500,Owner:{owner},Tags:["parent"],UUID:[I;{seed},9,{z},2]}}'
              for z in (0,1)))

    def snapshot():
        b.send('jepa inspect','say parents_done')
        actors=[]
        for line in b.proc.stdout:
            b.log.write(line)
            if '[JEPA] id=' in line:
                actors.append(dict(re.findall(r'(\w+)=(\S+)',line)))
            if 'parents_done' in line:
                break
        return actors

    b.sprint(4)
    parents=snapshot()
    if len(parents)!=2 or any(a['goal']!='breed' or a['driver']!='native' for a in parents):
        raise RuntimeError(f'Both parents must start breeding: {parents}')
    b.sprint(100)
    family=snapshot()
    if len(family)!=3 or any(a['species']!='wolf' for a in family):
        raise RuntimeError(f'Expected exactly three wolves: {family}')
    b.send('execute as @e[type=wolf,tag=!parent] run data get entity @s Age','say age_done')
    ages=[]
    for line in b.proc.stdout:
        b.log.write(line)
        if 'has the following entity data:' in line:
            ages.append(int(line.strip().split()[-1]))
        if 'age_done' in line:
            break
    if len(ages)!=1 or ages[0]>=0:
        raise RuntimeError(f'Expected a single puppy: {ages}')
    return dict(breeding_parents=len(parents), wolves=len(family), puppies=len(ages), age=ages[0])


def arena(b):
    b.wait('Done (')
    b.batch('gamerule minecraft:spawn_mobs false', 'forceload add -32 -32 31 31')
    for _ in range(50):
        b.sprint(100)
        b.send('execute if loaded -18 190 -18 if loaded 18 190 18 if loaded -18 190 18 '
               'if loaded 18 190 -18 run say arena_ready', 'say checked')
        ready = False
        for line in b.proc.stdout:
            b.log.write(line)
            if 'arena_ready' in line:
                ready = True
            if 'checked' in line:
                break
        if ready:
            break
    else:
        raise RuntimeError('Arena unavailable')
    b.batch('tick freeze', 'time set noon', 'gamerule minecraft:random_tick_speed 0',
            'jepa rebirth chance 0', 'jepa performance full',
            'jepa performance workers 0', 'fill -18 189 -18 18 195 18 glass hollow',
            'fill -17 189 -17 17 189 17 stone')


def measure(b, seed, runtime=False, face_owner=False):
    arena(b)
    if runtime:
        stats=b.stats(0)
        if stats.get('wolf_skills')!='on' or stats['model']!=f'{VERSION}/planner':
            raise RuntimeError('missing production flag or model')
        rows=[episode(b,index,scene,'runtime',side,seed,face_owner=face_owner)
              for index,(side,scene) in enumerate(((d,c) for d in (1,-1) for c in SCENES),1)]
        extra=dict(face_owner=True) if face_owner else dict(active_pair=active_pair(b,seed))
        return dict(seed=seed,species='wolf',runtime=True,trials=rows,**extra,
                    completed=sum(r['success'] for r in rows if r['scene']!='damage'),
                    attempts=sum(r['scene']!='damage' for r in rows),
                    damage_to_flee_ticks=[r['damage_to_flee_ticks'] for r in rows if r['scene']=='damage'])
    rows = []
    for side in (1, -1):
        for scene in SCENES:
            pair = len(rows)//len(POLICIES) + 1
            for policy in (POLICIES if side == 1 else POLICIES[::-1]):
                rows.append(episode(b, pair, scene, policy, side, seed))
            check_pair(rows[-len(POLICIES):])
    # Same open pad and subjects, restoring the legacy zero launch velocity.
    # Keep these out of the paired scores. Show both native tick phases.
    diagnostic = []
    for side, index in ((1, 1), (-1, len(SCENES)+1)):
        for _ in range(4):
            diagnostic.append(episode(b, index, 'open', 'rule', side, seed, settle=False))
            if len({r['parity'] for r in diagnostic if r['side'] == side}) == 2:
                break
    summary = {}
    for policy in POLICIES:
        normal = [r for r in rows if r['policy'] == policy and r['scene'] != 'damage']
        delays = [r['damage_to_flee_ticks'] for r in rows if r['policy'] == policy and r['scene'] == 'damage']
        summary[policy] = dict(completed=sum(r['success'] for r in normal), attempts=len(normal),
                               damage_to_flee_ticks=delays,
                               skill_predictions=sum(r['model_calls'] for r in rows if r['policy'] == policy))
    return dict(seed=seed, species='wolf', summary=summary, trials=rows, zero_motion=diagnostic)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=BUILD/'skill-trial.json')
    parser.add_argument('--seed', type=int, default=SEED)
    parser.add_argument('--jar', type=Path, default=BUILD/'nano.jar')
    parser.add_argument('--port', type=int, default=25575)
    parser.add_argument('--runtime', action='store_true',help='observe production wolf scoring without overriding the choice')
    parser.add_argument('--face-owner', action='store_true',help='change only the subject starting yaw in runtime trials')
    options = parser.parse_args()
    if options.face_owner and not options.runtime:
        parser.error('--face-owner requires --runtime')
    if not 0 < options.seed < 2**31:
        parser.error("seed must be positive and fit a signed 32-bit UUID component")
    output = options.output
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='skill-trial-', dir=output.parent) as tmp:
        lab = Path(tmp)
        prepare(lab, options.jar)
        if hashlib.sha256((lab/'jepa/active.bin').read_bytes()).hexdigest() != MODEL_SHA:
            raise RuntimeError('Requires the original shared model')
        props = lab/'server.properties'
        props.write_text(props.read_text().replace(f'server-port={PORT}', f'server-port={options.port}')
                         .replace(f'level-seed={SEED}', f'level-seed={options.seed}'))
        install(lab)
        args = [JDK/'java', '-Xmx2G', '-XX:TieredStopAtLevel=1', '-XX:ActiveProcessorCount=2',
                *(['-Djepa.wolfSkills=on'] if options.runtime else []), '-jar', 'fabric-server-launch.jar', 'nogui']
        with output.with_suffix('.log').open('w', buffering=1) as log, subprocess.Popen(
                args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True) as proc:
            b = Bench(proc, log)
            try:
                report = measure(b, options.seed, options.runtime, options.face_owner)
            finally:
                if proc.poll() is None:
                    b.send('stop')
                    for line in proc.stdout:
                        log.write(line)
            if proc.wait():
                raise RuntimeError(f'Server failed, see {log.name}')
        report['jar_sha256'] = hashlib.sha256((lab/'mods/nano.jar').read_bytes()).hexdigest()
        report['model_sha256'] = hashlib.sha256((lab/'jepa/active.bin').read_bytes()).hexdigest()
    output.write_text(json.dumps(report, indent=2)+'\n')
    print(report.get('summary',report.get('completed')))


if __name__ == '__main__':
    main()
