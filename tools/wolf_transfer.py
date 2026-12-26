"""Paired first-skill trials on isolated loopback worlds. Use only a configured EULA-accepted server."""
import argparse
from collections import Counter
import hashlib
import statistics
from itertools import product
import json
import math
from pathlib import Path
import subprocess
import tempfile

from skill_trial import (BUILD, JDK, MODEL_SHA, PORT, SEED, TRIAL, VERSION, Bench,
                         active_pair, arena, choice, inspect, install, prepare)

POLICIES = ('rule', 'breed', 'sight', 'v081', 'probe')
SEEDS = (6401, 6402)
WALLS = ('open', 'owner_blocked', 'mate_blocked')
LAYOUTS = ('square', 'oblique')
RANGES = {'near': (10.5, 4), 'far': (11.5, 6)}
FACES = ('owner', 'mate')
STEPS = (.25, .3125, .3125)


def cases(seed):
    # Cross movement with each factor, flipping the half fraction by world.
    for layout, distance, face in product(LAYOUTS, RANGES, FACES):
        movement = (layout == 'oblique') != (distance == 'far')
        for scene in WALLS + ('damage',):
            yield dict(layout=layout, distance=distance, moving=movement != (seed == SEEDS[1]), face=face, scene=scene)


def geometry(case):
    far, near = RANGES[case['distance']]
    if case['layout'] == 'square':
        return (far, 0), (0, near)
    # Reflect the owner across the forward axis, then incline both bearings.
    return (-far*.8, far*.6), (near*.6, near*.8)


def target_at(x, z, travel):
    length = math.hypot(x, z)
    return (x+.5-travel*z/length, 190, z+.5+travel*x/length)


def check_clearance(case):
    # The 5x5 hollow shell leaves three interior cells. Both the adult wolf
    # and stand fit inside a 0.7-wide horizontal envelope. The path is linear,
    # so checking both endpoints covers the whole segment.
    for tag, (x, z) in zip(('owner', 'mate'), geometry(case)):
        if case['scene'] != tag+'_blocked':
            continue
        for shift in (0, sum(STEPS) if case['moving'] else 0):
            a, _, c = target_at(x, z, shift)
            for center, pos in ((math.floor(x+.5), a), (math.floor(z+.5), c)):
                if not center-1 < pos-.35 < pos+.35 < center+2:
                    raise RuntimeError(f'Wall intersects {tag} at shift {shift}: {case}')


def spawn(b, seed, case, policy):
    check_clearance(case)
    b.batch('kill @e[type=!player]', 'fill -17 190 -17 17 194 17 air',
            'fill -17 189 -17 17 189 17 stone')
    b.sprint(25)
    leader, mate = geometry(case)
    x, z = leader
    u, v = mate
    dx, dz = leader if case['face'] == 'owner' else mate
    yaw = math.degrees(math.atan2(-dx, dz))
    cmds = []
    for name, (a, c) in (('owner', leader), ('mate', mate)):
        if case['scene'] == name+'_blocked':
            h, k = math.floor(a+.5), math.floor(c+.5)
            cmds.append(f'fill {h-2} 189 {k-2} {h+2} 194 {k+2} glass hollow')
    # Reuse individuals for both starting yaws and all scenes in one layout/range.
    family = 1 + LAYOUTS.index(case['layout'])*len(RANGES) + list(RANGES).index(case['distance'])
    owner = f'[I;{seed},84,{family},1]'
    wolf = f'OnGround:1b,PersistenceRequired:1b,InLove:500,Owner:{owner}'
    arm = 'runtime' if policy in ('probe', 'v081') else policy
    b.batch(*cmds, f'summon armor_stand {x+.5} 190 {z+.5} {{UUID:{owner},Tags:["leader"]}}',
            f'summon wolf {u+.5} 190 {v+.5} {{{wolf},NoAI:1b,Tags:["mate"],UUID:[I;{seed},84,{family},2]}}',
            f'summon wolf 0.5 190 0.5 {{{wolf},Motion:[0d,-0.08d,0d],Rotation:[{yaw}f,0f],'
            f'Tags:["trial","transfer","{arm}"],UUID:[I;{seed},84,{family},3]}}')
    if case['moving']:
        b.sprint(1)
        move_targets(b, case, STEPS[0])
        b.sprint(2)
    else:
        b.sprint(3)
    return inspect(b)


def move_targets(b, case, delta):
    # Script lateral displacements, identical across choices and wall scenes.
    commands = []
    for tag, (x, z) in zip(('leader', 'mate'), geometry(case)):
        length = math.hypot(x, z)
        commands.append(f'execute as @e[tag={tag}] at @s run tp @s ~{-delta*z/length} ~ ~{delta*x/length}')
    b.batch(*commands)


def prefer(policy, state):
    if policy in ('v081', 'probe'):
        expected = choice('runtime', state)
        if policy == 'v081':
            if 'wolf_rays' in state:
                raise RuntimeError('Unexpected extra rays in the original model arm')
            return expected
        if int(state['wolf_rays']) != 2:
            raise RuntimeError('Expected one pair of bounded rays')
        if {state[key] for key in ('follow_blocked', 'breed_blocked')} - {'true', 'false'}:
            raise RuntimeError('Invalid production probe reading')
        if state['follow_blocked'] == state['breed_blocked']:
            return expected
    else:
        if 'wolf_calls' in state or int(state['model_calls']) or int(state['trial_version']):
            raise RuntimeError('Control invoked skill scoring')
        if policy != 'sight':
            return choice(policy, state)
    if {state[key] for key in ('follow_blocked', 'breed_blocked')} - {'true', 'false'}:
        raise RuntimeError('Invalid probe reading')
    return 'BREED' if state['follow_blocked'] == 'true' and state['breed_blocked'] == 'false' else 'FOLLOW_OWNER'


def run_case(b, seed, index, case, policy):
    before = spawn(b, seed, case, policy)
    goal = prefer(policy, before)
    if (before['selected'] != goal or before['goal'] != goal.lower() or before['reason'] != 'active'
            or before['driver'] != 'native' or int(before['skill_ticks']) < 1
            or before['grounded'] != 'true' or before['subject'] != before['lineage']):
        raise RuntimeError(f'Invalid native start {goal}: {before}')
    delay = None
    if case['scene'] == 'damage':
        b.batch(f'damage {TRIAL} 1 minecraft:generic')
        b.sprint(1)
        after = inspect(b)
        delay = int(after['end_tick']) - int(before['trial_tick'])
        if (delay != 1 or after['damage'] != '1' or after['driver'] != 'jepa'
                or after['reason'] != 'flee' or after['goal'] != 'flee'):
            raise RuntimeError(f'Failed immediate preemption: {after}')
    else:
        if case['moving']:
            for step in STEPS[1:]:
                b.sprint(8)
                move_targets(b, case, step)
            b.sprint(131)
        else:
            b.sprint(147)
        after = inspect(b)
    if int(after['puppies']) > 1:
        raise RuntimeError('Multiple offspring')
    for tag, (x, z) in zip(('owner', 'mate'), geometry(case)):
        shifts = STEPS if case['moving'] else (0,)
        for state, field, offset in ((before, '_start', 0), (before, '_now', shifts[0]),
                                     (after, '_now', shifts[0] if delay else sum(shifts))):
            actual = tuple(map(float, state[tag+field].split(',')))
            if math.dist(target_at(x, z, offset), actual) > .001:
                raise RuntimeError(f'Unexpected {tag} {field}: {actual}, shift {offset}')
    if any(after[key] != before[key] for key in ('selected', 'lineage', 'model_calls')):
        raise RuntimeError('Trial identity or initial choice changed')
    row = dict(case=index, **case, policy=policy, selected=goal, success=after['success']=='true',
               reason='timeout' if after['reason']=='active' else after['reason'],
               ticks=(int(after['end_tick']) or int(after['trial_tick']))-int(before['start_tick']),
               damage_to_flee_ticks=delay, first_path=int(after['first_path']), puppies=int(after['puppies']))
    for key in ('lineage', 'subject', 'owner_id', 'mate_id', 'origin', 'owner_start', 'mate_start',
                'grounded', 'legal', 'yaw', 'pitch', 'start_health', 'start_hunger', 'start_fatigue',
                'start_mind', 'observation', 'start_tick', 'trial_tick', 'parity', 'follow_turn', 'breed_turn'):
        row[key] = before[key]
    row.update(owner_check=before['owner_now'], mate_check=before['mate_now'],
               owner_end=after['owner_now'], mate_end=after['mate_now'])
    row['calls'] = int(before.get('wolf_calls', 0))
    row['rays'] = int(before.get('wolf_rays', 2 if policy=='sight' else 0))
    if policy in ('v081', 'probe'):
        row.update(follow=float(before['wolf_follow']), breed=float(before['wolf_breed']))
        if int(after['end_calls'] if int(after['end_tick']) else after['wolf_calls']) != 2:
            raise RuntimeError('Repeated first-choice inference')
    if policy in ('probe', 'sight'):
        row.update(follow_blocked=before['follow_blocked']=='true', breed_blocked=before['breed_blocked']=='true')
    if policy == 'probe':
        row['probe_ns'] = int(before['wolf_probe_ns'])
    print(seed, index, case, policy, goal, row['reason'], flush=True)
    return row


def world(lab, port, seed, mode, policies, scenarios):
    props = lab/'server.properties'
    props.write_text(props.read_text().replace(f'server-port={PORT}', f'server-port={port}')
                     .replace(f'level-seed={SEED}', f'level-seed={seed}'))
    flags = [] if mode=='fixed' else ['-Djepa.wolfSkills=on']
    if mode=='probe':
        flags.append('-Djepa.wolfProbe=on')
    args = [JDK/'java', '-Xmx2G', '-XX:TieredStopAtLevel=1', '-XX:ActiveProcessorCount=2',
            *flags, '-jar', 'fabric-server-launch.jar', 'nogui']
    rows = []
    log_path = lab.parent/f'{seed}-{mode}.log'
    raw = log_path.with_suffix('.jsonl')
    with raw.open('w', buffering=1) as output, log_path.open('w', buffering=1) as log, subprocess.Popen(
            args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        b = Bench(proc, log)
        try:
            arena(b)
            stats = b.stats(0)
            if (stats['wolf_skills'] != ('on' if flags else 'off') or stats['model']!=f'{VERSION}/planner'
                    or stats['workers']!='0' or stats['profile']!='FULL'):
                raise RuntimeError(f'Unexpected settings: {stats}')
            for i, case in enumerate(scenarios, 1):
                for policy in policies if i % 2 else policies[::-1]:
                    row = run_case(b, seed, i, case, policy)
                    output.write(json.dumps(row)+'\n')
                    rows.append(row)
            family = active_pair(b, seed)
            output.write(json.dumps(family)+'\n')
        finally:
            if proc.poll() is None:
                b.send('stop')
                for line in proc.stdout:
                    log.write(line)
        if proc.wait():
            raise RuntimeError(f'Server failed, see {log.name}')
    return rows, family


def protocol_sha():
    root = Path(__file__).resolve().parents[1]
    files = [root/'tools'/name for name in ('wolf_transfer.py', 'skill_trial.py', 'scale_test.py')]
    files.extend(sorted((root/'tests').glob('SkillTrial*.java')))
    digest = hashlib.sha256(MODEL_SHA.encode())
    for path in files:
        digest.update(path.name.encode()+b'\0'+hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def launch(jar, port, seed, mode, policies, scenarios):
    tag = hashlib.sha256(jar.read_bytes()).hexdigest()
    work = BUILD/'wolf084'/tag/protocol_sha()
    work.mkdir(parents=True, exist_ok=True)
    saved = work/f'{seed}-{mode}.jsonl'
    done = saved.with_suffix('.done')
    if done.is_file():
        data = [json.loads(line) for line in saved.read_text().splitlines()]
        if (done.read_text() != hashlib.sha256(saved.read_bytes()).hexdigest()
                or len(data) != len(scenarios)*len(policies)+1):
            raise RuntimeError('Invalid checkpoint')
        return data[:-1], data[-1]
    if saved.exists():
        for suffix in ('.jsonl', '.log'):
            old = saved.with_suffix(suffix)
            old.rename(old.with_name(f'{old.stem}-{old.stat().st_mtime_ns}{suffix}'))
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        lab = Path(tmp)
        prepare(lab, jar)
        install(lab)
        if hashlib.sha256((lab/'jepa/active.bin').read_bytes()).hexdigest() != MODEL_SHA:
            raise RuntimeError('Requires the original shared model')
        rows, family = world(lab, port, seed, mode, policies, scenarios)
        if hashlib.sha256((lab/'jepa/active.bin').read_bytes()).hexdigest() != MODEL_SHA:
            raise RuntimeError('Active model changed')
        done.write_text(hashlib.sha256(saved.read_bytes()).hexdigest())
        return rows, family


PAIR_KEYS = ('case', 'scene', 'layout', 'distance', 'moving', 'face', 'lineage', 'subject',
             'owner_id', 'mate_id', 'origin', 'owner_start', 'mate_start', 'grounded', 'legal',
             'yaw', 'pitch', 'start_health', 'start_hunger', 'start_fatigue', 'start_mind', 'observation',
             'start_tick', 'trial_tick', 'follow_turn', 'breed_turn', 'owner_check', 'mate_check')


def check(rows):
    if Counter(r['policy'] for r in rows) != Counter(POLICIES):
        raise RuntimeError('Missing or duplicate policy')
    for key in PAIR_KEYS:
        if any(row[key] != rows[0][key] for row in rows):
            raise RuntimeError(f'Mismatch on {key}: {rows}')
    arms = {row['policy']:row for row in rows}
    for key in ('follow', 'breed'):
        if arms['probe'][key] != arms['v081'][key]:
            raise RuntimeError('Extra sight changed a model score')
        if arms['sight'][key+'_blocked'] != arms['probe'][key+'_blocked']:
            raise RuntimeError('Ablation and runtime sensors disagree')
    return {**{key:rows[0][key] for key in PAIR_KEYS},
            'arms':{p:{k:v for k,v in row.items() if k not in PAIR_KEYS and k!='policy'}
                    for p,row in arms.items()}}


def summarize(groups):
    summary = {}
    for policy in POLICIES:
        data = [g['arms'][policy] for g in groups]
        safe = [g for g in groups if g['scene']!='damage']
        hurt = [r for r in data if r['damage_to_flee_ticks'] is not None]
        stats = dict(attempts=len(safe), skill_calls=sum(r['calls'] for r in data),
                     extra_rays=sum(r['rays'] for r in data), damage=Counter(r['selected'] for r in hurt),
                     completion=sum(g['arms'][policy]['success'] for g in safe),
                     next_tick=sum(r['damage_to_flee_ticks']==1 for r in hurt))
        for key in ('scene','layout','distance','moving','face','seed'):
            stats[key] = {}
            for value in sorted({g[key] for g in safe}):
                arm = [g['arms'][policy] for g in safe if g[key]==value]
                stats[key][str(value).lower()] = dict(n=len(arm), successes=sum(r['success'] for r in arm),
                                                       breed=sum(r['selected']=='BREED' for r in arm))
        if policy=='probe':
            ns = sorted(r['probe_ns'] for r in data)
            stats.update(probe_ns_median=statistics.median(ns), probe_ns_p95=ns[math.ceil(.95*len(ns))-1])
        summary[policy] = stats
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=BUILD/'nano.jar')
    parser.add_argument('--port', type=int, default=25587)
    parser.add_argument('--output', type=Path, default=BUILD/'wolf084/wolf.json')
    opts = parser.parse_args()
    groups = []
    families = []
    protocol = protocol_sha()
    jar_sha = hashlib.sha256(opts.jar.read_bytes()).hexdigest()
    for seed in SEEDS:
        scenarios = list(cases(seed))
        rows = []
        for mode, policies in (('fixed', POLICIES[:3]), ('v081', ('v081',)), ('probe', ('probe',))):
            if protocol_sha()!=protocol:
                raise RuntimeError('Trial fixture changed during paired evaluation')
            if hashlib.sha256(opts.jar.read_bytes()).hexdigest() != jar_sha:
                raise RuntimeError('JAR changed during paired evaluation')
            batch, family = launch(opts.jar, opts.port, seed, mode, policies, scenarios)
            families.append(dict(seed=seed, mode=mode, **family))
            rows.extend(batch)
        for index in range(1, len(scenarios)+1):
            groups.append(dict(seed=seed, **check([row for row in rows if row['case']==index])))
    report = dict(jar_sha256=jar_sha, model_sha256=MODEL_SHA, protocol_sha256=protocol,
                  version=VERSION, seeds=SEEDS, active_pairs=families, summary=summarize(groups), groups=groups)
    opts.output.parent.mkdir(parents=True, exist_ok=True)
    opts.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(report['summary'])


if __name__ == '__main__':
    main()
