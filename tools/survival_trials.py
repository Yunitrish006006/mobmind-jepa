"""Measure completed survival tasks with paired actors on a disposable Fabric server.

From the repository root, run python3 tools/survival_trials.py. The configured
server, bundled Java, and accepted EULA used by scale_test.py are required.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from threading import Timer
from uuid import UUID
import zipfile

from navigation_test import COUNTERS, query
from scale_test import Bench, ROOT, SEED, prepare


PORT = 25581
Y = 190
SAMPLE_TICKS = 5
ESCAPE_DISTANCE = 8
ESCAPE_GAIN = 4
ESCAPE_HOLD = 10
DEADLINES = {'eat': 200, 'escape': 200, 'hunt': 300}
# Coordinates are relative to each arena's center on the X axis.
FOOD_PATCHES = ((-2, -2, 2, 2), (-3, 2, 3, 6), (-3, 3, 3, 7),
                (-5, 3, 1, 7), (-2, 5, 2, 9))
COW_STARTS = ((0.5, 0.5), (0.5, 0.5), (1.5, 0.5), (-0.5, 0.5), (0.5, 0.5))
ESCAPE_WOLVES = ((0.5, 3.25), (0.5, 3.75), (1.5, 3.5), (0.5, 3.75), (0.5, 3.5))
HUNT_WOLVES = ((0.5, 2.75), (0.5, 3.75), (1.5, 4.5), (0.5, 5.5), (0.5, 6.5))
SCENES = ('eat', 'escape', 'hunt')
MARKER = 'survival_sample_'


def actor(scene, case, role, x, z, species, hunger, yaw):
    words = (7603, SCENES.index(scene) + 1, case + 1, 1 if role == 'cow' else 2)
    uuid = str(UUID(int=int.from_bytes(b''.join(word.to_bytes(4, 'big') for word in words), 'big')))
    return dict(uuid=uuid, uuid_words=words, position=(x, Y, z), species=species,
                needs=(hunger, 0), yaw=yaw)


def scenarios(scene):
    rows = []
    for case, (x, z) in enumerate(COW_STARTS):
        center = 48 * (case - 2)
        cow_yaw = 180 if scene == 'hunt' else 0
        actors = {'cow': actor(scene, case, 'cow', center + x, z, 'cow',
                               95 if scene == 'eat' else 0, cow_yaw)}
        if scene != 'eat':
            wx, wz = (ESCAPE_WOLVES if scene == 'escape' else HUNT_WOLVES)[case]
            actors['wolf'] = actor(scene, case, 'wolf', center + wx, wz, 'wolf', 95, 180)
        patch = FOOD_PATCHES[case] if scene == 'eat' else None
        post = {'eat': (0, 2), 'escape': (0, -3), 'hunt': (0, 3)}[scene] if case == 4 else None
        rows.append(dict(case=case + 1, center_x=center, food_patch=patch, stone_post=post,
                         actors=actors))
    return rows


def prepare_server(lab, jar):
    prepare(lab, jar)
    props = lab / 'server.properties'
    settings = dict(line.split('=', 1) for line in props.read_text().splitlines())
    settings.update({'server-port': str(PORT), 'white-list': 'true'})
    props.write_text(''.join(f'{key}={value}\n' for key, value in settings.items()))


def configure(bench):
    bench.wait('Done (')
    bench.batch('tick freeze', 'gamerule minecraft:spawn_mobs false',
                'gamerule minecraft:random_tick_speed 0', 'forceload add -128 -32 127 31',
                'jepa performance full', 'jepa performance workers 0',
                'jepa mode full', 'jepa rebirth chance 0', 'jepa memory off')
    bench.expected.update(profile='FULL', workers='0')
    rebirth = query(bench, 'jepa rebirth', '[JEPA] mode=')
    memory = query(bench, 'jepa memory', '[JEPA] memory_mode=')
    if not rebirth.startswith('FULL chance=0% pending=0 ') or not memory.startswith('off '):
        raise RuntimeError(f'Unexpected mode, rebirth, or memory setting: {rebirth}, {memory}')
    bench.sprint(620)
    return dict(mode='FULL', profile='FULL', workers=0, memory='off', rebirth_chance=0,
                players=0, seed=SEED)


def build_arenas(bench, cases):
    cmds = []
    for row in cases:
        c = row['center_x']
        cmds.extend((f'fill {c-18} 189 -22 {c+18} 189 26 stone',
                     f'fill {c-18} 190 -22 {c+18} 192 -22 stone',
                     f'fill {c-18} 190 26 {c+18} 192 26 stone',
                     f'fill {c-18} 190 -21 {c-18} 192 25 stone',
                     f'fill {c+18} 190 -21 {c+18} 192 25 stone',
                     f'fill {c-17} 190 -21 {c+17} 192 25 air'))
        if row['food_patch']:
            x1, z1, x2, z2 = row['food_patch']
            cmds.append(f'fill {c+x1} 189 {z1} {c+x2} 189 {z2} grass_block')
        if row['stone_post']:
            x, z = row['stone_post']
            cmds.append(f'fill {c+x} 190 {z} {c+x} 191 {z} stone')
    bench.batch(*cmds)
    conditions = []
    for row in cases:
        c = row['center_x']
        conditions.extend((f'if block {c-18} 192 -22 stone', f'if block {c+18} 192 26 stone'))
        if row['food_patch']:
            x1, z1, x2, z2 = row['food_patch']
            conditions.extend((f'if block {c+x1} 189 {z1} grass_block',
                               f'if block {c+x2} 189 {z2} grass_block'))
        if row['stone_post']:
            x, z = row['stone_post']
            conditions.append(f'if block {c+x} 191 {z} stone')
    query(bench, f'execute {" ".join(conditions)} run say survival_arena_ready',
          'survival_arena_ready')


def spawn(bench, actors):
    cmds = []
    for spec in actors.values():
        x, y, z = spec['position']
        uuid = '[I;' + ','.join(map(str, spec['uuid_words'])) + ']'
        yaw = spec['yaw']
        cmds.extend((f'summon {spec["species"]} {x} {y} {z} '
                     f'{{UUID:{uuid},Tags:["survival_trial"],PersistenceRequired:1b,'
                     f'OnGround:1b,Rotation:[{yaw}f,0f]}}',
                     f'execute as {spec["uuid"]} run jepa needs {spec["needs"][0]} {spec["needs"][1]}'))
    bench.batch(*cmds)


def snapshot(bench, actors):
    cmds = []
    for name, spec in actors.items():
        uuid = spec['uuid']
        cmds.extend((f'say {MARKER}{name}', f'data get entity {uuid} Pos',
                     f'data get entity {uuid} Health', f'execute as {uuid} run jepa inspect'))
    bench.send(*cmds, 'say survival_snapshot_done')
    result = {}
    state = None
    for line in bench.proc.stdout:
        bench.log.write(line)
        if 'survival_snapshot_done' in line:
            break
        if MARKER in line:
            name = line.strip().split(MARKER, 1)[1]
            state = result[name] = dict(position=None, health=None)
        elif 'has the following entity data: ' in line:
            raw = line.strip().split('has the following entity data: ', 1)[1]
            if raw.startswith('['):
                state['position'] = [float(v.strip().removesuffix('d')) for v in raw[1:-1].split(',')]
            else:
                state['health'] = float(raw.removesuffix('f'))
        elif '[JEPA] id=' in line:
            fields = dict(re.findall(r'(\w+)=(\S+)', line))
            state.update({k: int(fields[k]) for k in ('decisions', 'eat_ticks', 'hits', 'bites', 'damage')})
            state.update({k: fields[k] for k in ('species', 'goal', 'memory_mode')})
            state['hunger'] = float(fields['hunger'])
    else:
        raise RuntimeError('Server exited during survival snapshot')
    if result.keys() != actors.keys():
        raise RuntimeError('Incomplete survival snapshot')
    return result


def distance(first, last):
    return math.hypot(first[0] - last[0], first[2] - last[2])


def movement(samples, role):
    positions = [sample[role]['position'] for sample in samples if sample[role]['position'] is not None]
    return dict(sampled_path_blocks=round(sum(distance(a, b) for a, b in zip(positions, positions[1:])), 3),
                displacement_blocks=round(distance(positions[0], positions[-1]), 3))


def score(scene, samples):
    initial, final = samples[0], samples[-1]
    result = {'movement': {role: movement(samples, role) for role in initial if role != 'tick'}}
    if scene == 'eat':
        cow = initial['cow']
        completed = next((s for s in samples if s['cow'].get('eat_ticks', 0) > cow['eat_ticks']
                          and s['cow']['hunger'] < cow['hunger']), None)
    else:
        distances = []
        for sample in samples:
            cow, wolf = sample['cow']['position'], sample['wolf']['position']
            distances.append(distance(cow, wolf) if cow is not None and wolf is not None else None)
        result['separation_blocks'] = dict(initial=round(distances[0], 3),
                                           maximum=round(max(d for d in distances if d is not None), 3),
                                           final=round(distances[-1], 3) if distances[-1] is not None else None)
        if scene == 'escape':
            safe_since = None
            completed = None
            for sample, gap in zip(samples, distances):
                health = sample['cow']['health']
                if not health or not sample['wolf']['health'] or gap is None or (
                        gap < ESCAPE_DISTANCE or gap - distances[0] < ESCAPE_GAIN):
                    safe_since = None
                    continue
                if safe_since is None:
                    safe_since = sample['tick']
                if sample['tick'] - safe_since >= ESCAPE_HOLD and final['cow']['health']:
                    completed = sample
                    break
            result['cow_survived'] = bool(final['cow']['health'])
        else:
            completed = next((s for s in samples if s['wolf'].get('hits', 0) > initial['wolf']['hits']
                              and s['wolf'].get('bites', 0) > initial['wolf']['bites']
                              and s['cow']['health'] is not None
                              and s['cow']['health'] < initial['cow']['health']), None)
            death = next((s['tick'] for s in samples if s['cow']['health'] == 0), None)
            if death is None and final['cow']['health'] is None:
                raise RuntimeError('Prey disappeared without an observed death')
            result['prey_died'] = death is not None
            result['prey_death_tick'] = death
    result['success'] = completed is not None
    result['completion_tick'] = completed['tick'] if completed else None
    return result


def run_trial(bench, scene, mode, cases, timer_lab=None):
    bench.batch('kill @e[tag=survival_trial]')
    bench.sprint(25)
    bench.batch('kill @e[type=item]', 'time set noon', f'jepa performance navigation {mode}')
    bench.expected['navigation'] = mode
    bench.stats(0)
    build_arenas(bench, cases)
    actors = {f'{row["case"]}_{role}': spec for row in cases for role, spec in row['actors'].items()}
    spawn(bench, actors)
    before = bench.stats(len(actors))
    first = snapshot(bench, actors)
    for name, spec in actors.items():
        state = first[name]
        if (state['position'] != list(spec['position']) or not state['health'] or state['decisions']
                or state['hunger'] != spec['needs'][0] or state['species'] != spec['species']
                or state['memory_mode'] != 'off'):
            raise RuntimeError(f'Unexpected initial state for case actor {name}: {state}')
    samples = [(0, first)]
    if timer_lab:
        query(bench, 'completionprobe run0', f'Completion started {len(actors)}')
    start = bench.game_time()
    for tick in range(SAMPLE_TICKS, DEADLINES[scene] + 1, SAMPLE_TICKS):
        bench.sprint(SAMPLE_TICKS - 1)  # Frozen 26.4 adds one tick after each sprint.
        elapsed = bench.game_time() - start
        if elapsed != tick:
            raise RuntimeError(f'Expected {tick} elapsed game ticks, measured {elapsed}')
        samples.append((elapsed, snapshot(bench, actors)))
    if timer_lab:
        query(bench, 'completionprobe end', f'Completion saved {len(actors)}')
        timers = {r['uuid']: r for r in json.loads((timer_lab / 'tasks.json').read_text())}
    alive = sum(bool(state['health']) for state in samples[-1][1].values())
    after = bench.stats(alive)
    if int(after['predictions']) <= int(before['predictions']) or after['submitted'] != before['submitted']:
        raise RuntimeError('No synchronous planner activity during trials')
    results = []
    for row in cases:
        trace = [dict(tick=tick, **{role: states[f'{row["case"]}_{role}'] for role in row['actors']})
                 for tick, states in samples]
        for role in row['actors']:
            if not any(sample[role].get('decisions', 0) for sample in trace):
                raise RuntimeError(f'Inactive {role} in case {row["case"]}')
            if any(sample[role]['health'] and 'decisions' not in sample[role] for sample in trace):
                raise RuntimeError(f'Unmanaged live {role} in case {row["case"]}')
        result = dict(case=row['case'], **score(scene, trace), samples=trace)
        if timer_lab:
            role = 'wolf' if scene == 'hunt' else 'cow'
            timer = timers[row['actors'][role]['uuid']]
            # Escape also requires survival to the deadline. A dead subject
            # cannot incur further AI costs after its final step.
            stop = DEADLINES[scene] if scene == 'escape' else result['completion_tick'] or DEADLINES[scene]
            end = min(stop, timer['ticks'])
            if end < stop and trace[-1][role]['health']:
                raise RuntimeError('Missing CPU samples for a live subject')
            cost = timer['cumulative'][end]
            if cost <= 0 or cost > timer['cpu']:
                raise RuntimeError('Invalid subject CPU time')
            result.update(subject_cpu_ns=cost, subject_ticks=end)
        results.append(result)
    counters = {k: int(after[k]) - int(before[k]) for k in COUNTERS}
    if mode == 'off' and any(counters[k] for k in COUNTERS if k != 'nav_paths'):
        raise RuntimeError(f'Unexpected steering or terrain activity with navigation off: {counters}')
    return dict(scene=scene, navigation=mode, results=results, counter_delta=counters)


def summary(trial):
    results = trial['results']
    times = [r['completion_tick'] for r in results if r['success']]
    outcomes = dict(successes=len(times), trials=len(results), success_rate=len(times) / len(results),
                    median_completion_ticks=median(times) if times else None,
                    median_movement={role: {metric: median(r['movement'][role][metric] for r in results)
                                            for metric in values}
                                     for role, values in results[0]['movement'].items()})
    if trial['scene'] == 'hunt':
        outcomes['prey_deaths'] = sum(r['prey_died'] for r in results)
    if 'subject_cpu_ns' in results[0]:
        total = sum(r['subject_cpu_ns'] for r in results) / 1e6
        outcomes.update(cpu_ms=total, cpu_ms_per_success=total/len(times) if times else None)
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=ROOT / 'build/nano.jar')
    parser.add_argument('--cpu', action='store_true', help='also time the task subject through completion')
    args = parser.parse_args()
    if not args.jar.is_file():
        parser.error(f'Mod jar not found: {args.jar}')
    lab = Path(tempfile.mkdtemp(prefix='survival-', dir=ROOT / 'build'))
    prepare_server(lab, args.jar)
    if args.cpu:
        from completion_test import install
        install(lab)
    with zipfile.ZipFile(lab / 'mods/nano.jar') as archive:
        version = json.loads(archive.read('fabric.mod.json'))['version']
    cases = {scene: scenarios(scene) for scene in SCENES}
    report = dict(version=version, schema_version=1, port=PORT,
                  jar_sha256=hashlib.sha256((lab / 'mods/nano.jar').read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  sample_ticks=SAMPLE_TICKS, deadline_ticks=DEADLINES, scenarios=cases, trials=[],
                  arena=dict(x_half_width=18, floor_y=189, z_bounds=[-22, 26], wall_height=3,
                             floor='stone', natural_spawns=False, random_ticks=False),
                  criteria=dict(eat='Cow hunger below initial hunger and positive delta in eat_ticks',
                                escape=f'Both alive with horizontal separation >= {ESCAPE_DISTANCE} blocks '
                                f'and gain >= {ESCAPE_GAIN} blocks for {ESCAPE_HOLD} sampled ticks; '
                                'cow alive at deadline',
                                hunt='Wolf hits and bites increase and the paired cow loses health; '
                                'record attainment and prey death separately'),
                  limitations=['Completion time is the first qualifying sample in game ticks.',
                               'Movement is horizontal distance between sampled positions.',
                               'UUIDs and start states are paired; entity RNG and runtime IDs are not fixed.',
                               'Five layouts per scene in one seed; no population inference.'])
    command = [str(ROOT / 'tools/jdk/bin/java'), '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
    if (lab / 'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    output = lab / 'survival.json'
    print(f'Starting isolated server in {lab.relative_to(ROOT)}', flush=True)
    with (lab / 'server.log').open('w', buffering=1) as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        bench = Bench(proc, log)
        watchdog = Timer(480, proc.kill)
        watchdog.start()
        try:
            report['settings'] = configure(bench)
            if args.cpu:
                # Exercise the same mixin and planner before taking CPU samples.
                run_trial(bench, 'eat', 'off', cases['eat'], lab)
            for scene, order in zip(SCENES, (('off', 'on'), ('on', 'off'), ('off', 'on'))):
                for mode in (order[::-1] if args.cpu else order):
                    trial = run_trial(bench, scene, mode, cases[scene], lab if args.cpu else None)
                    trial['summary'] = summary(trial)
                    report['trials'].append(trial)
                    print(scene, mode, trial['summary'], trial['counter_delta'], flush=True)
        finally:
            if proc.poll() is None:
                bench.send('stop')
                for line in proc.stdout:
                    log.write(line)
            proc.wait()
            watchdog.cancel()
    if proc.returncode != 0:
        raise RuntimeError(f'Unexpected server exit, see {lab.relative_to(ROOT) / "server.log"}')
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS {output.relative_to(ROOT)}', flush=True)


if __name__ == '__main__':
    main()
