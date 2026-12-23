"""Paired, test-only wolf skill trials in a fresh loopback world. No model fitting."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from scale_test import Bench, PORT, ROOT, SEED, prepare

BUILD = ROOT/'build'
JDK = ROOT/'tools/jdk/bin'
SCENES = ('open', 'owner_blocked', 'mate_blocked', 'damage')
POLICIES = ('rule', 'candidate')
TRIAL = '@e[tag=trial,limit=1]'


def install(lab):
    classes = lab/'classes'
    mixin = next((lab/'libraries/net/fabricmc/sponge-mixin').rglob('*.jar'))
    cp = f'{lab}/mods/nano.jar:{BUILD}/cp/*:{mixin}'
    subprocess.run([JDK/'javac', '--release', '25', '-proc:none', '-cp', cp, '-d', classes,
                    ROOT/'tests/SkillTrial.java', ROOT/'tests/SkillTrialMixin.java'], check=True)
    with zipfile.ZipFile(lab/'mods/skill-trial.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(schemaVersion=1, id='skill_trial',
                     version='1.0.0', environment='server', mixins=['trial.mixins.json'])))
        jar.writestr('trial.mixins.json', json.dumps(dict(required=True, package='fixture.mixin',
                     compatibilityLevel='JAVA_21', mixins=['SkillTrialMixin'], injectors=dict(defaultRequire=1))))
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


def episode(b, index, scene, policy, side):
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
    owner = f'[I;{SEED},8,{index},1]'
    yaw = 0 if side == 1 else 180
    wolf = f'OnGround:1b,PersistenceRequired:1b,InLove:500,Owner:{owner},Rotation:[{yaw}f,0f]'
    b.batch(f'summon armor_stand {x+.5} 190 0.5 {{UUID:{owner}}}',
            f'summon wolf 0.5 190 {z+.5} {{{wolf},NoAI:1b,UUID:[I;{SEED},8,{index},2]}}',
            f'summon wolf 0.5 190 0.5 {{{wolf},Tags:["trial","{policy}"],UUID:[I;{SEED},8,{index},3]}}')
    # Observe the first choice before the next five-tick wolf decision. A
    # path can already end on that decision and must count as an outcome.
    b.sprint(3)
    before = inspect(b)
    expected = 'FOLLOW_OWNER' if policy == 'rule' else 'BREED'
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
    reason = after['reason']
    if reason == 'active':
        reason = 'timeout'
    end = int(after['end_tick']) or int(after['trial_tick'])
    row = dict(scene=scene, side=side, policy=policy, lineage=before['lineage'], legal=before['legal'].split(','),
               selected=before['selected'], success=after['success'] == 'true', reason=reason,
               ticks=end-int(before['start_tick']), damage_to_flee_ticks=delay)
    print(row, flush=True)
    return row


def measure(b):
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
    rows = []
    for side in (1, -1):
        for scene in SCENES:
            pair = len(rows)//2 + 1
            for policy in (POLICIES if side == 1 else POLICIES[::-1]):
                rows.append(episode(b, pair, scene, policy, side))
            if rows[-2]['lineage'] != rows[-1]['lineage']:
                raise RuntimeError('Mismatched subject identities')
    summary = {}
    for policy in POLICIES:
        normal = [r for r in rows if r['policy'] == policy and r['scene'] != 'damage']
        delays = [r['damage_to_flee_ticks'] for r in rows if r['policy'] == policy and r['scene'] == 'damage']
        summary[policy] = dict(completed=sum(r['success'] for r in normal), attempts=len(normal),
                               damage_to_flee_ticks=delays)
    return dict(seed=SEED, species='wolf', summary=summary, trials=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=BUILD/'skill-trial.json')
    parser.add_argument('--port', type=int, default=25575)
    options = parser.parse_args()
    output = options.output
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='skill-trial-', dir=BUILD) as tmp:
        lab = Path(tmp)
        prepare(lab, BUILD/'nano.jar')
        props = lab/'server.properties'
        props.write_text(props.read_text().replace(f'server-port={PORT}', f'server-port={options.port}'))
        install(lab)
        args = [JDK/'java', '-Xmx2G', '-XX:TieredStopAtLevel=1', '-XX:ActiveProcessorCount=2',
                '-jar', 'fabric-server-launch.jar', 'nogui']
        with output.with_suffix('.log').open('w', buffering=1) as log, subprocess.Popen(
                args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True) as proc:
            b = Bench(proc, log)
            try:
                report = measure(b)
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
    print(report['summary'])


if __name__ == '__main__':
    main()
