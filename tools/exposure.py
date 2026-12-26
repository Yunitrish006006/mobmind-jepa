"""Timed native magma exposure after a safe run-in in isolated, paired bank rooms."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import random
import re
import shutil
import struct
import sys
import tempfile
from uuid import NAMESPACE_OID, UUID, uuid5

if __package__:
    from . import banks
else:
    import banks

base, cap, old, require = banks.base, banks.cap, banks.old, banks.require
ROOT = old.BUILD / 'exposure083'
SPLITS = dict(train=[38301, 38302, 38321, 38322], valid=[38303, 38323], test=[38304, 38324])
RESERVED = [38305, 38325]
SEEDS = tuple(sorted(seed for group in SPLITS.values() for seed in group))
REPEATS = 7
SCENES = tuple(f'{layout}-{trial}-{condition}' for layout in banks.LAYOUTS
               for trial in range(REPEATS) for condition in ('safe', 'contact'))
MARKER = 'jepa_exposure_scene'
DURATIONS = dict(bank=28, central=38)


def cohort(seed):
    require(seed in SEEDS, 'unexpected exposure world')
    return 'central' if seed >= 38321 else 'bank'


def duration(seed):
    return DURATIONS[cohort(seed)]


def onset(seed, scene):
    layout, trial, _ = scene.split('-')
    spread = 5 if cohort(seed) == 'central' else 11
    return 35 + (list(banks.LAYOUTS).index(layout) + 3 * int(trial)) % spread


def setup(seed, scene):
    require(seed in SEEDS and scene in SCENES, 'unexpected seed or scene')
    layout, trial, _ = scene.split('-')
    layout += trial
    actors = {}
    for i, name in enumerate(cap.SOURCES.values()):
        rng = random.Random(f'bank/{seed}/{layout}/{name}')
        actors[name] = dict(
            id=str(uuid5(NAMESPACE_OID, f'jepa-083/{seed}/{layout}/{name}')),
            x=(i % 3 - 1) * 24 + rng.randint(-2, 2),
            z=(i // 3 * 2 - 1) * 14 + rng.randint(-2, 2),
            direction=rng.choice((-1, 1)), side=rng.choice((-1, 1)),
            spawn_x=rng.choice((-1, 0, 1)), skew=rng.randint(-16, 16),
            offset=rng.randint(-1, 1),
        )
    return actors


def spawn(seed, scene):
    layout = scene.split('-')[0]
    actors = setup(seed, scene)
    origin = -1 if cohort(seed) == 'central' else -6
    # Complete the safe run-in terrain before creating any subjects.
    for actor in actors.values():
        yield from banks.terrain(layout, 'safe', actor)
    for name, a in actors.items():
        words = ','.join(map(str, struct.unpack('>4i', UUID(a['id']).bytes)))
        tags = {'slime': ',Size:3', 'bat': ',BatFlags:0b,NoGravity:1b'}.get(name, '')
        yaw = (0 if a['direction'] == 1 else 180) + a['skew']
        y = 302 if name == 'bat' else 300
        z = a['z'] + a['direction'] * (origin + a['offset'])
        yield (f'summon {name} {a["x"] + a["spawn_x"] + .5} {y} {z + .5} '
               f'{{UUID:[I;{words}],PersistenceRequired:1b,Rotation:[{yaw}f,0f],Tags:["jepa_nano"]{tags}}}')
        yield f'execute as {a["id"]} run jepa needs 0 0'


def expose(seed, scene, actors):
    layout, trial, _ = scene.split('-')
    width, length, _ = banks.LAYOUTS[layout]
    # Only replace stone. Leave the water, wooden bridges, and stone exits intact.
    low, reach = -8 + int(trial) % 2, width + 3
    high = low + length + 6
    if cohort(seed) == 'central':
        low, high, reach = -7, 7, 7
    for actor in actors.values():
        x = actor['x']
        z0, z1 = banks.interval(actor, low, high)
        yield f'fill {x-reach} 299 {z0} {x+reach} 299 {z1} magma_block replace stone'


def snapshot(lines, actors, initial):
    cap.require_line(lines, 'There are 0 of a max of')
    states = [cap.fields(line) for line in lines if '[JEPA] id=' in line]
    require(len(states) == len(actors) and {a['species'] for a in states} == set(actors),
            'missing or duplicate actor')
    for state in states:
        require(state['lineage'] == actors[state['species']]['id'] and state['manual'] == 'true'
                and state['life'] == '1' and float(state['hp']) > 0, f'wrong individual {state}')
        if initial:
            require((state['hunger'], state['fatigue'], state['damage']) == ('0.0', '0.0', '0'),
                    f'wrong starting needs {state}')
    rebirth = cap.fields(cap.require_line(lines, '[JEPA] mode='))
    require(all(rebirth.get(k) == v for k, v in banks.REBIRTH.items()), 'unexpected rebirth or death')
    clock = cap.require_line(lines, 'The game time is ')
    return int(re.search(r'The game time is (\d+)', clock)[1])


def run(c, seed):
    cap.batch(c, 'whitelist on', 'gamerule minecraft:spawn_mobs false')
    # Load in strips so a cold chunk cache stays within the normal watchdog limit.
    for x in range(-48, 48, 16):
        cap.batch(c, f'forceload add {x} -32 {x+15} 31')
    for _ in range(180):
        cap.sprint(c, 100)
        corners = ' '.join(f'if loaded {x} 300 {z}' for x in (-35, 35) for z in (-25, 25))
        if any('banks_ready' in line for line in cap.batch(c, f'execute {corners} run say banks_ready')):
            break
    else:
        raise RuntimeError('enclosure chunks did not load')
    cap.batch(c, 'tick freeze', 'gamerule minecraft:random_tick_speed 0')
    data = c.lab / 'jepa/data'
    for scene in SCENES:
        print('start', seed, scene, flush=True)
        actors = setup(seed, scene)
        condition = scene.split('-')[-1]
        cap.batch(c, f'say {MARKER} {scene}', 'jepa clear', 'kill @e[type=!player]', 'time set midnight')
        cap.sprint(c, 24)
        before = set(data.glob('*.jep'))
        cap.batch(c, 'kill @e[type=item]', *spawn(seed, scene))
        inspect = ('time query gametime', 'list', 'jepa inspect', 'jepa rebirth')
        origin = snapshot(cap.batch(c, *inspect), actors, True)
        cap.require_line(cap.batch(c, 'jepa collect start'), '[JEPA] collect start ')
        cap.sprint(c, onset(seed, scene) - 1)
        require(snapshot(cap.batch(c, *inspect), actors, False) - origin == onset(seed, scene), 'run-in clock')
        if condition == 'contact':
            changes = cap.batch(c, *expose(seed, scene, actors), 'time query gametime')
            cap.require_line(changes, f'The game time is {origin + onset(seed, scene)}')
            require(sum('Successfully filled' in line for line in changes) == len(actors), 'patch failure')
        cap.sprint(c, duration(seed) - 1)
        lines = cap.batch(c, 'jepa collect stop', *inspect)
        cap.require_line(lines, '[JEPA] collect stop ')
        require(snapshot(lines, actors, False) - origin == onset(seed, scene) + duration(seed), 'recording clock')
        added = set(data.glob('*.jep')) - before
        require(len(added) == 1, f'{seed}/{scene}: unexpected recording count')
        added.pop().rename(data / f'{scene}.jep')


def capture(seed, port):
    require(seed in SEEDS and 1 <= port <= 65535, 'unexpected seed or port')
    c, lab = cap.prepare_lab()
    print('Lab', lab, flush=True)
    old.write(lab / 'jepa/settings.json', old.SETTINGS)
    c.proc = None
    try:
        c.launch(seed, port)
        run(c, seed)
    finally:
        if c.proc is not None and c.proc.poll() is None:
            c.stop()
        elif hasattr(c, 'log'):
            c.log.close()
    return lab


def describe_session(seed, scene, log, path, model, prior_rows):
    context = f'{seed}/{scene}'
    lines = log.splitlines()
    inspections = [stage.splitlines() for stage in log.split('jepa_capture_stage')
                   if '[JEPA] id=' in stage and 'There are 0 of a max of' in stage]
    actors = setup(seed, scene)
    require(len(inspections) == 3, f'{context}: missing actor checkpoints')
    start, switch, end = [snapshot(stage, actors, i == 0) for i, stage in enumerate(inspections)]
    expected = [start, start + onset(seed, scene), start + onset(seed, scene) + duration(seed)]
    if scene.endswith('-contact'):
        expected.insert(2, switch)
        intervention = log.split('[JEPA] collect start ')[1].split('[JEPA] collect stop ')[0]
        require(intervention.count('Successfully filled') == len(actors), f'{context}: missing patch')
    times = list(map(int, re.findall(r'The game time is (\d+)', log)))
    require(times == expected and switch - start == onset(seed, scene) and end - switch == duration(seed),
            f'{context}: incorrect recording clock')
    for stage in inspections[:2]:
        require(all(cap.fields(line)['injuries'] == '0' for line in stage if '[JEPA] id=' in line),
                f'{context}: injury before intervention')
    ticks = end - start
    starts = [cap.fields(line) for line in lines if '[JEPA] collect start ' in line]
    stops = [cap.fields(line) for line in lines if '[JEPA] collect stop ' in line]
    require(len(starts) == len(stops) == 1 and
            log.index('The game time is') < log.index('[JEPA] collect start ') <
            log.index('[JEPA] collect stop ') < log.rindex('The game time is'),
            f'{context}: invalid recording boundaries')
    stats = dict(actors=str(len(cap.SOURCES)), model=model, workers='0', submitted='0', failures='0', dropped='0')
    session = banks.historical.recording(path, seed, scene)
    for state, rows in ((starts[0], prior_rows), (stops[0], prior_rows + session['rows'])):
        require(all(state.get(k) == v for k, v in stats.items()) and state.get('rows') == str(rows),
                f'{context}: recorder mismatch {state}')

    initial = {a['species']: a for a in (cap.fields(line) for line in inspections[0] if '[JEPA] id=' in line)}
    for line in inspections[-1]:
        if '[JEPA] id=' not in line:
            continue
        actor = cap.fields(line)
        name = actor['species']
        count = session['sources'][name]
        require(0 < count['rows'] <= ticks // 5, f'{context}: impossible row count for {name}')
        injuries = int(actor['injuries'])
        heat = int(actor['heat'])
        require(injuries == heat and actor['falls'] == actor['attacks'] == '0' and actor['life'] == '1',
                f'{context}: non-contact injury or life change {actor}')
        require(0 <= count['damage_events'] <= injuries, f'{context}: damage label without heat injury for {name}')
        if scene.endswith('-safe'):
            require(injuries == 0 and count['damage_events'] == 0, f'{context}: damage in safe control for {name}')
        require(float(actor['hp']) <= float(initial[name]['hp']), f'{context}: unexplained health gain')
        count.update(start_hp=float(initial[name]['hp']), traits=initial[name].get('traits'),
                     heat_injuries=heat, unlabelled_heat=heat - count['damage_events'], final_hp=float(actor['hp']))
    session.update(ticks=ticks, onset=onset(seed, scene), lost=[])
    return session


def describe(lab, seed):
    lab = lab.resolve()
    require(lab.parent == old.BUILD and lab.name.startswith('rebirth-'), 'expected an isolated lab')
    require(json.loads((lab / 'jepa/settings.json').read_text()) == old.SETTINGS, 'runtime settings')
    prop = (lab / 'server.properties').read_text().splitlines()
    require({f'level-seed={seed}', f'level-name=lab{seed}', 'server-ip=127.0.0.1',
             'online-mode=true', 'difficulty=normal'} <= set(prop), f'{seed}: wrong world settings')
    runtime = {key: old.sha(lab / key) for key in (*base.RUNTIME, 'fabric-server-launch.jar')}
    active = (lab / 'jepa/active.bin').read_bytes()
    require(len(active) == 62488 and active[:4] == b'NAN2', f'{seed}: wrong model format')
    model = f'{struct.unpack_from(">q", active, 4)[0]}/planner'
    data = lab / 'jepa/data'
    require({p.stem for p in data.glob('*.jep')} == set(SCENES), f'{seed}: incomplete scene set')
    log = lab / f'{seed}.log'
    content = log.read_text()
    require(not re.search(r'joined the game|left the game|capture stopped:|\[JEPA\] java\.|/ERROR\]', content),
            f'{seed}: connection or recorder error')
    require('Stopping server' in content and all(
            f"Saving chunks for level 'ServerLevel[lab{seed}]'/minecraft:{dimension}" in content
            for dimension in ('overworld', 'the_end', 'the_nether')),
            f'{seed}: incomplete server shutdown')
    parts = re.split(rf'{MARKER} (\S+)\n', content)
    require(tuple(parts[1::2]) == SCENES, f'{seed}: missing or unordered scene markers')
    setup_log = parts[0]
    require('banks_ready' in setup_log and 'The game is frozen' in setup_log,
            f'{seed}: missing enclosure or freeze confirmation')
    loads = [int(n) for n in re.findall(r'Marked (\d+) chunks in minecraft:overworld', setup_log)]
    require(loads in ([24], [4] * 6), f'{seed}: incomplete chunk loads')
    sessions = []
    rows = 0
    for scene, log_part in zip(parts[1::2], parts[2::2]):
        session = describe_session(seed, scene, log_part, data / f'{scene}.jep', model, rows)
        if scene.endswith('-contact'):
            for name, current in session['sources'].items():
                prior = sessions[-1]['sources'][name]
                require(current['traits'] and current['traits'] == prior['traits']
                        and current['start_hp'] == prior['start_hp'], f'{seed}/{scene}/{name}: initial mismatch')
        sessions.append(session)
        rows += session['rows']
    return dict(seed=seed, protocol=cohort(seed), rows=rows, runtime=runtime, model=model, players=0, dropped=0,
                chunk_loads=loads, log_sha256=old.sha(log), sessions=sessions)


def export(labs, destination):
    require(set(labs) == set(SEEDS), 'expected all eight fixed seeds')
    destination = destination.resolve()
    root = ROOT.resolve()
    require(destination.is_relative_to(root) and destination != root and not destination.exists(),
            'expected a fresh output directory inside build/exposure083')
    worlds = [describe(labs[seed], seed) for seed in SEEDS]
    runtime = worlds[0]['runtime']
    require(all(w['runtime'] == runtime for w in worlds), 'runtime or model changed')
    require(runtime['jepa/active.bin'] == old.sha(cap.SERVER / 'jepa/active.bin'), 'active model changed')
    for split, seeds in SPLITS.items():
        sessions = [s for world in worlds if world['seed'] in seeds for s in world['sessions']]
        for name in cap.SOURCES.values():
            require(sum(s['sources'][name]['moving'] for s in sessions) > 0, f'{split}: no movement for {name}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='export-', dir=destination.parent) as temp:
        stage = Path(temp) / 'data'
        stage.mkdir()
        for world in worlds:
            seed = world['seed']
            folder = stage / str(seed)
            folder.mkdir()
            for session in world['sessions']:
                filename = session['scene'] + '.jep'
                target = folder / filename
                shutil.copyfile(labs[seed] / 'jepa/data' / filename, target)
                require(old.sha(target) == session['sha256'], f'{seed}/{filename}: copy mismatch')
        sources = [Path(__file__), *(Path(mod.__file__) for mod in (banks, base, banks.historical, cap, old)),
                   Path(cap.__file__).with_name('capture.py')]
        old.write(stage / 'manifest.json', dict(splits=SPLITS, reserved=RESERVED,
                  durations=DURATIONS, repeats=REPEATS, scenes=SCENES, collector={p.name: old.sha(p) for p in sources},
                  worlds=worlds, settings=old.SETTINGS))
        stage.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    collect = actions.add_parser('capture', help='capture one fixed seed in a fresh lab')
    collect.add_argument('seed', choices=SEEDS, type=int)
    collect.add_argument('--port', type=int, default=25585)
    reconcile = actions.add_parser('export', help='verify and export the eight labs in ascending seed order')
    reconcile.add_argument('labs', type=Path, nargs=len(SEEDS))
    reconcile.add_argument('--output', type=Path, default=ROOT / 'data')
    args = parser.parse_args()
    if args.action == 'capture':
        with redirect_stdout(sys.stderr):
            path = capture(args.seed, args.port)
    else:
        path = export(dict(zip(SEEDS, args.labs)), args.output)
    print(path)


if __name__ == '__main__':
    main()
