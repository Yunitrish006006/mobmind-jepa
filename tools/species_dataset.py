"""Isolated four-session JEP2 coverage study. No training or model promotion."""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile

if __package__:
    from . import capture_species as cap
else:
    import capture_species as cap

SEEDS = {'train': 27101, 'valid': 27102, 'test': 27103}
RESERVED = 27104
SETTINGS = dict(mode='TEST', species=[], chance=0, workers=0)
SCENES = ('flat-control', 'flat-damage', 'obstacles-control', 'obstacles-damage')
PULSES = 7
STEP = 30
MINIMUM = 5
BUILD = cap.ROOT / 'build'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protocol(split):
    # Keep each pair identical, vary spawn headings and obstacle placement across worlds.
    variant = list(SEEDS).index(split)
    actors = {}
    for index, (code, name) in enumerate(cap.SOURCES.items()):
        x, z = (index % 3 - 1) * 16, (index // 3 * 2 - 1) * 9
        actors[name] = dict(source=code, uuid=str(cap.identity(name)), center=[x, z],
                            pose=[x + .5, 192 if name == 'bat' else 190, z - 2.5,
                                  (variant - 1) * 20], hunger=0, fatigue=0)
    return dict(version=1, split=split, seed=SEEDS[split], actors=actors,
                settings=SETTINGS, ticks=(PULSES + 1) * STEP,
                obstacle_offset=variant - 1, scenes=list(SCENES),
                damage=dict(type='minecraft:generic', amount=.1,
                            ticks=list(range(STEP, (PULSES + 1) * STEP, STEP))))


def arena(plan, scene):
    yield 'jepa clear'
    for species, actor in plan['actors'].items():
        x, z = actor['center']
        yield f'fill {x-7} 189 {z-7} {x+7} 197 {z+7} stone hollow'
        if scene.startswith('obstacles'):
            dx = x + plan['obstacle_offset']
            yield f'fill {dx-2} 190 {z} {dx+2} 193 {z} oak_planks'
            yield f'fill {x-4} 190 {z+3} {x+4} 190 {z+3} stone'
        yield cap.summon(species, *actor['pose'])
        yield f'execute as {actor["uuid"]} run jepa needs 0 0'


def check_actors(lines, plan, initial):
    cap.require_line(lines, 'There are 0 of a max of')
    actors = [cap.fields(line) for line in lines if '[JEPA] id=' in line]
    if len(actors) != len(plan['actors']) or {a['species'] for a in actors} != set(plan['actors']):
        raise ValueError('expected the six isolated actors')
    for a in actors:
        if (a['lineage'] != plan['actors'][a['species']]['uuid'] or a['manual'] != 'true'
                or a['hits'] != '0' or float(a['hp']) <= 0
                or initial and (a['hunger'], a['fatigue'], a['damage']) != ('0.0', '0.0', '0')):
            raise ValueError(f'unexpected actor state: {a}')


def game_time(c):
    for line in cap.batch(c, 'time query gametime'):
        match = re.search(r'The game time is (\d+)', line)
        if match:
            return int(match[1])
    raise RuntimeError('missing capture clock')


def run(c, plan):
    cap.batch(c, 'whitelist on', 'gamerule minecraft:spawn_mobs false', 'forceload add -48 -48 47 47')
    for _ in range(30):
        cap.sprint(c, 100)
        checks = ' '.join(f'if loaded {x} 190 {z}' for x in (-24, 24) for z in (-24, 24))
        lines = cap.batch(c, f'execute {checks} run say jepa_capture_ready')
        if any('jepa_capture_ready' in line for line in lines):
            break
    else:
        raise RuntimeError('arena not loaded')
    cap.batch(c, 'tick freeze', 'time set midnight', 'kill @e[type=!player]')
    data = c.lab / 'jepa/data'
    for scene in SCENES:
        before = set(data.glob('*.jep'))
        cap.batch(c, *arena(plan, scene))
        check_actors(cap.batch(c, 'list', 'jepa inspect'), plan, True)
        cap.require_line(cap.batch(c, 'jepa collect start'), '[JEPA] collect start ')
        origin = game_time(c)
        for interval in range(1, PULSES + 2):
            # The frozen server advances one extra tick around each sprint.
            cap.sprint(c, STEP - 1)
            if game_time(c) - origin != interval * STEP:
                raise RuntimeError(f'{scene}: incorrect time at interval {interval}')
            if scene.endswith('damage') and interval <= PULSES:
                cap.batch(c, *(f'damage {a["uuid"]} 0.1 minecraft:generic'
                               for a in plan['actors'].values()))
        lines = cap.batch(c, 'jepa collect stop', 'list', 'jepa inspect')
        cap.require_line(lines, '[JEPA] collect stop ')
        check_actors(lines, plan, False)
        added = set(data.glob('*.jep')) - before
        if len(added) != 1:
            raise ValueError(f'{scene}: expected one recording')
        added.pop().rename(data / f'{scene}.jep')


def recording(path, seed, scene):
    report = cap.summarize(path, seed)
    report.pop('recording')
    report.update(scene=scene, sha256=sha(path))
    for name, count in report['sources'].items():
        count['no_damage'] = count['rows'] - count['damage_events']
        count['motion_rows'] = 0
        events = count['damage_events']
        if (count['no_damage'] < MINIMUM or
                not (MINIMUM <= events <= PULSES if scene.endswith('damage') else events == 0)):
            raise ValueError(f'{scene}: insufficient or unexpected damage coverage for {name}: {count}')
    with path.open('rb') as handle:
        handle.read(4)
        while raw := handle.read(cap.ROW.size):
            code, _, *values = cap.ROW.unpack(raw)
            name = cap.SOURCES[code]
            # Observed velocity, not just an action request.
            if name == 'bat':
                moving = abs(values[121]) > .01 and values[124] == 0
            elif name == 'slime':
                moving = values[132] > 0 and values[124] == 1 and values[144 + 124] == 0
            else:
                moving = values[124] == 1 and abs(values[120]) + abs(values[122]) > .01
            if moving:
                report['sources'][name]['motion_rows'] += 1
    return report


def describe(folder, split, port):
    plan = protocol(split)
    seed = plan['seed']
    if json.loads((folder / 'jepa/settings.json').read_text()) != SETTINGS:
        raise ValueError('settings mismatch')
    properties = (folder / 'server.properties').read_text().splitlines()
    if not {f'level-seed={seed}', 'server-ip=127.0.0.1', f'server-port={port}'}.issubset(properties):
        raise ValueError('server properties mismatch')
    data = folder / 'jepa/data'
    if {p.stem for p in data.glob('*.jep')} != set(SCENES):
        raise ValueError('missing or extra recordings')
    sessions = [recording(data / f'{scene}.jep', seed, scene) for scene in SCENES]
    totals = {}
    for name in cap.SOURCES.values():
        totals[name] = {key: sum(s['sources'][name][key] for s in sessions)
                        for key in ('rows', 'damage_events', 'no_damage', 'motion_rows')}
        if not totals[name]['motion_rows']:
            raise ValueError(f'{split}: no observed movement for {name}')
    weight = folder / 'jepa/active.bin'
    model = weight.read_bytes()
    if len(model) != 62488 or model[:4] != b'NAN2':
        raise ValueError('invalid planner model')
    expected = f'{struct.unpack_from(">q", model, 4)[0]}/planner'
    log = folder / f'{seed}.log'
    text = log.read_text()
    if re.search(r'joined the game|left the game|capture stopped:|\[JEPA\] java\.', text):
        raise ValueError('player connection or recorder failure')
    clock = list(map(int, re.findall(r'The game time is (\d+)', text)))
    n = PULSES + 2
    if len(clock) != n * len(SCENES) or any(
            clock[i+j] != clock[i] + STEP*j for i in range(0, len(clock), n) for j in range(n)):
        raise ValueError('incorrect recorded scene timing')
    stats = [cap.fields(line) for line in text.splitlines() if '[JEPA] collect stop ' in line]
    if len(stats) != len(sessions):
        raise ValueError('missing recorder stats')
    rows = 0
    for stat, session in zip(stats, sessions):
        rows += session['rows']  # Nano.stats reports cumulative writes, including closed files.
        if any(stat.get(k) != v for k, v in dict(actors='6', rows=str(rows), dropped='0',
                                                 model=expected, workers='0', submitted='0').items()):
            raise ValueError(f'recorder mismatch: {stat}')
    if not 1 <= port <= 65535:
        raise ValueError('invalid port')
    return dict(plan=plan, port=port, model=expected, rows=rows, dropped=0, players=0,
                totals=totals, sessions=sessions, log_sha256=sha(log),
                hashes={name: sha(folder / name) for name in
                        ('jepa/active.bin', 'mods/nano.jar', 'mods/fabric-api.jar', 'server.jar')},
                collector_sha256=sha(Path(__file__)), helper_sha256=sha(Path(cap.__file__)),
                repeat=f'python3 tools/species_dataset.py capture {split} --port {port}')


def write(path, obj):
    with path.open('x') as handle:
        json.dump(obj, handle, indent=2)
        handle.write('\n')


def capture(split, port):
    if not 1 <= port <= 65535:
        raise ValueError('invalid port')
    c, lab = cap.prepare_lab()
    print(f'Capture lab {lab}', file=sys.stderr, flush=True)
    plan = protocol(split)
    active = lab / 'jepa/active.bin'
    digest = sha(active)
    write(lab / 'jepa/settings.json', SETTINGS)
    c.proc = None
    try:
        c.launch(plan['seed'], port)
        run(c, plan)
    finally:
        if c.proc is not None and c.proc.poll() is None:
            c.stop()
        elif hasattr(c, 'log'):
            c.log.close()
    if sha(active) != digest:
        raise ValueError('active model changed')
    path = lab / 'split.json'
    write(path, describe(lab, split, port))
    return path


def verify(paths):
    if BUILD.is_symlink():
        raise ValueError('build must be local')
    inputs = {}
    for path in paths:
        path = path.resolve()
        if path.parent.parent != BUILD or path.name != 'split.json':
            raise ValueError('expected a local build/<lab>/split.json')
        report = json.loads(path.read_text())
        split = report['plan']['split']
        if split not in SEEDS or split in inputs:
            raise ValueError('unknown or repeated split')
        if report != describe(path.parent, split, report['port']):
            raise ValueError(f'{split}: manifest mismatch')
        inputs[split] = (path, report)
    if set(inputs) != set(SEEDS):
        raise ValueError('need train, valid and test')
    if any(r['hashes'] != inputs['train'][1]['hashes'] for _, r in inputs.values()):
        raise ValueError('runtime or weight mismatch')
    dest = Path(tempfile.mkdtemp(dir=BUILD, prefix='species-dataset-'))
    for split, (path, report) in inputs.items():
        (dest / split).mkdir()
        for s in report['sessions']:
            name = s['scene'] + '.jep'
            copy = dest / split / name
            shutil.copyfile(path.parent / 'jepa/data' / name, copy)
            if sha(copy) != s['sha256']:
                raise ValueError(f'{split}: copy mismatch')
    # The manifest marks a completed export. Partial copies never have one.
    manifest = dest / 'manifest.json'
    write(manifest, dict(reserved=RESERVED, minimum=MINIMUM,
                         splits={k: inputs[k][1] for k in SEEDS}))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('plan')
    record = commands.add_parser('capture')
    record.add_argument('split', choices=SEEDS)
    record.add_argument('--port', type=int, default=25570)
    commands.add_parser('verify').add_argument('reports', type=Path, nargs=3)
    args = parser.parse_args()
    try:
        if args.command == 'plan':
            print(json.dumps(dict(reserved=RESERVED, plans=list(map(protocol, SEEDS))), indent=2))
        elif args.command == 'capture':
            with redirect_stdout(sys.stderr):
                path = capture(args.split, args.port)
            print(path)
        else:
            print(verify(args.reports))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
