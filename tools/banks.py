"""Collect paired six-species streambank JEP2 sessions in loopback worlds."""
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
    from . import habitat_export as historical, habitats as base
else:
    import habitat_export as historical
    import habitats as base

cap, old, require = base.cap, base.old, base.require
BUILD = old.BUILD
DESTINATION = BUILD / 'banks082/data'
SPLITS = dict(train=[38201, 38202], valid=[38203], test=[38204])
RESERVED = 38205
SEEDS = tuple(seed for group in SPLITS.values() for seed in group)
# Each entry defines lane half-width, patch length, and downstream obstruction.
LAYOUTS = {
    'reed': (2, 5, 'none'),
    'ford': (3, 6, 'bridge'),
    'bend': (2, 7, 'bend'),
    'islet': (3, 5, 'islet'),
    'ledge': (2, 6, 'ledge'),
    'spill': (3, 7, 'spill'),
    'walk': (4, 5, 'bridge'),
    'gate': (4, 7, 'gate'),
}
SCENES = tuple(f'{layout}-{condition}' for layout in LAYOUTS for condition in ('safe', 'contact'))
STEP = 30
TICKS = 120
MARKER = 'jepa_bank_scene'
REBIRTH = dict(mode='TEST', chance='0%', pending='0', deaths='0', queued='0', reborn='0')


def plan(seed, scene):
    require(seed in SEEDS and scene in SCENES, 'unexpected seed or scene')
    layout, _ = scene.split('-')
    actors = {}
    for i, name in enumerate(cap.SOURCES.values()):
        rng = random.Random(f'bank/{seed}/{layout}/{name}')
        actors[name] = dict(
            id=str(uuid5(NAMESPACE_OID, f'jepa-082/{seed}/{layout}/{name}')),
            x=(i % 3 - 1) * 24 + rng.randint(-2, 2),
            z=(i // 3 * 2 - 1) * 14 + rng.randint(-2, 2),
            direction=rng.choice((-1, 1)), side=rng.choice((-1, 1)),
            spawn_x=rng.choice((-1, 0, 1)), skew=rng.randint(-16, 16),
            offset=rng.randint(-1, 1),
        )
    return actors


def interval(a, low, high):
    return sorted((a['z'] + a['direction'] * low, a['z'] + a['direction'] * high))


def terrain(layout, condition, a):
    width, length, obstacle = LAYOUTS[layout]
    x, z, side = a['x'], a['z'], a['side']
    # Clear earlier terrain from inside the enclosure being built for this scene.
    yield f'fill {x-9} 299 {z-9} {x+9} 307 {z+9} stone hollow'
    channel_x, channel_end = sorted((x + side * (width + 1), x + side * (width + 2)))
    yield f'fill {channel_x} 298 {z-8} {channel_end} 298 {z+8} stone'
    yield f'fill {channel_x} 299 {z-8} {channel_end} 299 {z+8} water'
    floor = 'magma_block' if condition == 'contact' else 'stone'
    start = -7 + a['offset']
    z0, z1 = interval(a, start, start + length)
    patch_width = width + (1 if obstacle in ('ledge', 'spill') else 0)
    wall_x, edge = sorted((x - patch_width * side, x + width * side))
    yield f'fill {wall_x} 299 {z0} {edge} 299 {z1} {floor}'
    z0, z1 = interval(a, 3 + a['offset'], 4 + a['offset'])
    if obstacle in ('bridge', 'islet'):
        yield f'fill {channel_x} 299 {z0} {channel_end} 299 {z1} oak_planks'
    if obstacle in ('bend', 'islet', 'ledge', 'spill', 'gate'):
        inner_x, outer_x = sorted((x - side * width, x - side * (width + 2)))
        yield f'fill {inner_x} 300 {z0} {outer_x} 300 {z1} cobblestone'
    if obstacle == 'gate':
        yield f'fill {channel_x} 300 {z0} {channel_end} 301 {z1} oak_planks'


def spawn(seed, scene):
    layout, condition = scene.split('-')
    actors = plan(seed, scene)
    # Terrain is complete before any subjects are created.
    for actor in actors.values():
        yield from terrain(layout, condition, actor)
    for name, a in actors.items():
        words = ','.join(map(str, struct.unpack('>4i', UUID(a['id']).bytes)))
        tags = {'slime': ',Size:3', 'bat': ',BatFlags:0b,NoGravity:1b'}.get(name, '')
        yaw = (0 if a['direction'] == 1 else 180) + a['skew']
        y = 302 if name == 'bat' else 300
        z = a['z'] + a['direction'] * (-6 + a['offset'])
        yield (f'summon {name} {a["x"] + a["spawn_x"] + .5} {y} {z + .5} '
               f'{{UUID:[I;{words}],PersistenceRequired:1b,Rotation:[{yaw}f,0f],Tags:["jepa_nano"]{tags}}}')
        yield f'execute as {a["id"]} run jepa needs 0 0'


def check(lines, seed, scene, *, initial):
    context = f'{seed}/{scene}'
    cap.require_line(lines, 'There are 0 of a max of')
    expected = plan(seed, scene)
    actors = [cap.fields(line) for line in lines if '[JEPA] id=' in line]
    require(len(actors) == len(expected) and {a['species'] for a in actors} == set(expected),
            f'{context}: missing or duplicate actors')
    for a in actors:
        require(a['lineage'] == expected[a['species']]['id'] and a['manual'] == 'true'
                and float(a['hp']) > 0, f'{context}: unexpected actor {a}')
        if initial:
            require((a['hunger'], a['fatigue'], a['damage']) == ('0.0', '0.0', '0'),
                    f'{context}: unmatched starting state {a}')
    rebirth = cap.fields(cap.require_line(lines, '[JEPA] mode='))
    require(all(rebirth.get(key) == value for key, value in REBIRTH.items()),
            f'{context}: unexpected death or rebirth {rebirth}')


def run(c, seed):
    cap.batch(c, 'whitelist on', 'gamerule minecraft:spawn_mobs false', 'forceload add -48 -32 47 31')
    for _ in range(50):
        cap.sprint(c, 100)
        positions = ' '.join(f'if loaded {x} 300 {z}' for x in (-35, 35) for z in (-25, 25))
        if any('jepa_banks_ready' in line for line in cap.batch(c, f'execute {positions} run say jepa_banks_ready')):
            break
    else:
        raise RuntimeError('bank enclosure chunks did not load')
    cap.batch(c, 'tick freeze', 'gamerule minecraft:random_tick_speed 0')
    data = c.lab / 'jepa/data'
    for scene in SCENES:
        print('start', seed, scene, flush=True)
        cap.batch(c, f'say {MARKER} {scene}', 'jepa clear', 'kill @e[type=!player]', 'time set midnight')
        cap.sprint(c, 24)
        before = set(data.glob('*.jep'))
        cap.batch(c, 'kill @e[type=item]', *spawn(seed, scene))
        check(cap.batch(c, 'list', 'jepa inspect', 'jepa rebirth'), seed, scene, initial=True)
        cap.require_line(cap.batch(c, 'jepa collect start'), '[JEPA] collect start ')
        origin = old.game_time(c)
        for elapsed in range(STEP, TICKS + 1, STEP):
            cap.sprint(c, STEP - 1)
            require(old.game_time(c) - origin == elapsed, f'{seed}/{scene}: unexpected clock')
            if elapsed < TICKS:
                check(cap.batch(c, 'list', 'jepa inspect', 'jepa rebirth'), seed, scene, initial=False)
        lines = cap.batch(c, 'jepa collect stop', 'list', 'jepa inspect', 'jepa rebirth')
        cap.require_line(lines, '[JEPA] collect stop ')
        check(lines, seed, scene, initial=False)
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
    expected = TICKS // STEP + 1
    require(len(inspections) == expected, f'{context}: missing actor checkpoints')
    for i, stage in enumerate(inspections):
        check(stage, seed, scene, initial=i == 0)
    times = list(map(int, re.findall(r'The game time is (\d+)', log)))
    require(len(times) == expected and times == list(range(times[0], times[0] + TICKS + 1, STEP)),
            f'{context}: incorrect recording clock')
    starts = [cap.fields(line) for line in lines if '[JEPA] collect start ' in line]
    stops = [cap.fields(line) for line in lines if '[JEPA] collect stop ' in line]
    require(len(starts) == len(stops) == 1 and
            log.index('[JEPA] collect start ') < log.index('The game time is') < log.index('[JEPA] collect stop '),
            f'{context}: invalid recording boundaries')
    stats = dict(actors=str(len(cap.SOURCES)), model=model, workers='0', submitted='0', failures='0', dropped='0')
    session = historical.recording(path, seed, scene)
    for state, rows in ((starts[0], prior_rows), (stops[0], prior_rows + session['rows'])):
        require(all(state.get(k) == v for k, v in stats.items()) and state.get('rows') == str(rows),
                f'{context}: recorder mismatch {state}')

    for line in inspections[-1]:
        if '[JEPA] id=' not in line:
            continue
        actor = cap.fields(line)
        name = actor['species']
        count = session['sources'][name]
        require(0 < count['rows'] <= TICKS // 5, f'{context}: impossible row count for {name}')
        injuries = int(actor['injuries'])
        heat = int(actor['heat'])
        require(injuries == heat and actor['falls'] == actor['attacks'] == '0' and actor['life'] == '1',
                f'{context}: non-contact injury or life change {actor}')
        require(injuries > 0 or count['damage_events'] == 0, f'{context}: damage label without heat injury for {name}')
        if scene.endswith('-safe'):
            require(injuries == 0 and count['damage_events'] == 0, f'{context}: damage in safe control for {name}')
        count.update(heat_injuries=heat, final_hp=float(actor['hp']))
    session.update(ticks=TICKS, lost=[])
    return session


def describe(lab, seed):
    lab = lab.resolve()
    require(lab.parent == BUILD and lab.name.startswith('rebirth-'), 'expected an isolated lab')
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
    sessions = []
    rows = 0
    for scene, log_part in zip(parts[1::2], parts[2::2]):
        session = describe_session(seed, scene, log_part, data / f'{scene}.jep', model, rows)
        sessions.append(session)
        rows += session['rows']
    return dict(seed=seed, rows=rows, runtime=runtime, model=model, players=0, dropped=0,
                log_sha256=old.sha(log), sessions=sessions)


def export(labs, destination):
    require(set(labs) == set(SEEDS), 'expected all four fixed seeds')
    destination = destination.resolve()
    root = BUILD / 'banks082'
    require(destination.is_relative_to(root) and destination != root and not destination.exists(),
            'expected a fresh output directory inside build/banks082')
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
        sources = [Path(__file__), *(Path(mod.__file__) for mod in (base, historical, cap, old)),
                   Path(cap.__file__).with_name('capture.py')]
        old.write(stage / 'manifest.json', dict(splits=SPLITS, reserved=RESERVED,
                  ticks=TICKS, scenes=SCENES, collector={p.name: old.sha(p) for p in sources},
                  worlds=worlds, settings=old.SETTINGS))
        stage.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    collect = actions.add_parser('capture', help='capture one fixed seed in a fresh lab')
    collect.add_argument('seed', choices=SEEDS, type=int)
    collect.add_argument('--port', type=int, default=25581)
    reconcile = actions.add_parser('export', help='verify and export all four labs in ascending seed order')
    reconcile.add_argument('labs', type=Path, nargs=len(SEEDS))
    reconcile.add_argument('--output', type=Path, default=DESTINATION)
    args = parser.parse_args()
    if args.action == 'capture':
        with redirect_stdout(sys.stderr):
            path = capture(args.seed, args.port)
    else:
        path = export(dict(zip(SEEDS, args.labs)), args.output)
    print(path)


if __name__ == '__main__':
    main()
