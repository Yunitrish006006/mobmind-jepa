"""Collect or validate isolated, six-species JEP2 data for future training."""
import argparse
from contextlib import redirect_stdout
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'server'
PORT = 25570
ROW = struct.Struct('>Bq272f')
SOURCES = {0: 'villager', 2: 'cow', 3: 'wolf', 4: 'zombie', 5: 'slime', 6: 'bat'}
SCENE = {
    'villager': (-11.5, 190, 0.5, 0),
    'zombie': (-11.5, 190, 1.5, 180),
    'cow': (12.5, 190, 0.5, 0),
    'wolf': (12.5, 190, 1.5, 180),
    'slime': (0.5, 190, 12.5, 0),
    'bat': (0.5, 192, -11.5, 0),
}
RUNTIME_FILES = ('fabric-server-launch.jar', 'server.jar', 'eula.txt')


def summarize(path, expected_seed=None):
    """Check a whole session, using the same damage label as training/readout.py."""
    path = Path(path)
    counts = {name: dict(rows=0, damage_events=0) for name in SOURCES.values()}
    seed = expected_seed
    with path.open('rb') as handle:
        if handle.read(4) != b'JEP2':
            raise ValueError(f'{path}: expected JEP2 header')
        index = 0
        while raw := handle.read(ROW.size):
            index += 1
            if len(raw) != ROW.size:
                raise ValueError(f'{path}: truncated row {index}')
            source, row_seed, *values = ROW.unpack(raw)
            if source not in SOURCES:
                kind = 'player' if source == 1 else f'unknown source {source}'
                raise ValueError(f'{path}: {kind} at row {index}')
            if seed is None:
                seed = row_seed
            if row_seed != seed:
                raise ValueError(f'{path}: expected seed {seed}, found {row_seed} at row {index}')
            if any(not math.isfinite(value) or abs(value) > 100 for value in values):
                raise ValueError(f'{path}: invalid value at row {index}')
            for start in (0, 144):
                for ray in range(start, start + 120, 8):
                    if not (0 <= values[ray] <= 1.001 and
                            math.isclose(sum(values[ray+1:ray+8]), 1, abs_tol=1.001e-5)):
                        raise ValueError(f'{path}: invalid ray at row {index}')
            count = counts[SOURCES[source]]
            count['rows'] += 1
            if values[144+123] < values[123] - 1e-5 or values[144+127] > values[127]:
                count['damage_events'] += 1
    missing = [name for name, count in counts.items() if not count['rows']]
    if missing:
        raise ValueError(f'{path}: missing sources {", ".join(missing)}')
    return dict(recording=str(path), seed=seed, rows=index, players=0, sources=counts)


def distinct_seeds(seeds):
    if len(set(seeds)) != len(seeds):
        raise ValueError('each session must have a distinct world seed')


def seed_ticks(spec):
    try:
        seed, ticks = map(int, spec.split(':'))
        if not (-2**63 <= seed < 2**63 and 25 <= ticks < 2**31):
            raise ValueError
        return seed, ticks
    except ValueError as error:
        raise argparse.ArgumentTypeError('expected SEED:TICKS with a signed 64-bit seed and 25–2147483647 ticks') from error


def identity(species):
    code = next(code for code, name in SOURCES.items() if name == species)
    return UUID(fields=(0x4a455032, 0, 0x4000, 0x80, code, 0x10000000 + code))


def summon(species, x, y, z, yaw):
    parts = struct.unpack('>4i', identity(species).bytes)
    uuid = ','.join(map(str, parts))
    extra = ',BatFlags:0b,NoGravity:1b' if species == 'bat' else ''
    return (f'summon {species} {x} {y} {z} {{UUID:[I;{uuid}],PersistenceRequired:1b,'
            f'Rotation:[{yaw}f,0f],Tags:["jepa_nano"]{extra}}}')


def batch(c, *commands):
    c.send(*commands, 'say jepa_capture_stage')
    lines = []
    for line in c.proc.stdout:
        c.log.write(line)
        if 'jepa_capture_stage' in line:
            if any(re.search(r'ERROR|Unknown|Incorrect|Invalid|joined the game|left the game',
                             line) for line in lines):
                raise RuntimeError(f'capture command or server check failed; see {c.log.name}')
            return lines
        lines.append(line)
    raise RuntimeError(f'server exited during capture; see {c.log.name}')


def require_line(lines, token):
    for line in lines:
        if token in line:
            return line
    raise RuntimeError(f'missing server evidence: {token}')


def fields(line):
    return dict(re.findall(r'(\w+)=(\S+)', line))


def sprint(c, ticks):
    c.send(f'tick sprint {ticks}')
    c.wait_for('Sprint completed')


def run_scene(c, ticks, expected_model):
    batch(c, 'whitelist on', 'gamerule minecraft:spawn_mobs false', 'forceload add -48 -48 47 47')
    for _ in range(30):
        sprint(c, 100)
        lines = batch(c, 'execute if loaded -24 190 -24 if loaded 24 190 -24 '
                      'if loaded -24 190 24 if loaded 24 190 24 run say jepa_capture_ready')
        if any('jepa_capture_ready' in line for line in lines):
            break
    else:
        raise RuntimeError('capture arena chunks did not load')
    batch(c, 'tick freeze', 'time set midnight', 'jepa clear', 'kill @e[type=!player]',
          'fill -24 189 -24 24 189 24 stone', 'fill -24 190 -24 24 196 24 glass hollow',
          'fill -23 190 -23 23 195 23 air',
          'fill -7 190 -6 -7 193 4 oak_planks', 'fill 3 189 -5 7 189 -2 water',
          'fill -3 189 5 3 189 8 grass_block')
    batch(c, *(summon(species, *pose) for species, pose in SCENE.items()),
          *(f'execute as {identity(species)} run jepa needs 0 0' for species in SCENE))
    lines = batch(c, 'list', 'jepa inspect', 'jepa stats')
    require_line(lines, 'There are 0 of a max of')
    actual = {row['species']: row for row in (
        fields(line) for line in lines if '[JEPA] id=' in line)}
    if len(actual) != len(SCENE) or any(
        actual.get(species, {}).get('lineage') != str(identity(species))
        or actual[species].get('manual') != 'true'
        or actual[species].get('hunger') != '0.0' or actual[species].get('fatigue') != '0.0'
        for species in SCENE
    ):
        raise RuntimeError(f'capture actors did not match the fixed starting state: {actual}')
    initial = fields(require_line(lines, '[JEPA] stats '))
    if (initial['actors'] != str(len(SCENE)) or initial['workers'] != '0'
            or initial['model'] != expected_model):
        raise RuntimeError(f'capture settings did not match the required model and actors: {initial}')
    require_line(batch(c, 'jepa collect start'), '[JEPA] collect start ')
    sprint(c, ticks)
    lines = batch(c, 'jepa collect stop', 'list')
    require_line(lines, 'There are 0 of a max of')
    final = fields(require_line(lines, '[JEPA] collect stop '))
    if final['dropped'] != '0' or final['model'] != initial['model'] or final['submitted'] != '0':
        raise RuntimeError(f'capture dropped rows or changed inference settings: {final}')
    return int(final['rows'])


def prepare_lab():
    # capture.py creates its production-data directory at import even in isolated mode.
    # Require it to exist first so the isolated collector never creates anything there.
    if not (SERVER / 'jepa/data').is_dir():
        raise ValueError('capture setup requires the existing server/jepa/data directory')
    if (ROOT / 'build').is_symlink():
        raise ValueError('capture requires a local build directory')
    eula = SERVER / 'eula.txt'
    if not eula.is_file() or not re.search(r'^\s*eula\s*=\s*true\s*$', eula.read_text(), re.M):
        raise ValueError('capture requires an existing accepted server/eula.txt')
    required = [*(SERVER / name for name in RUNTIME_FILES), SERVER / 'mods/fabric-api.jar',
                SERVER / 'mods/nano.jar', SERVER / 'jepa/active.bin', ROOT / 'tools/jdk/bin/java']
    if any(not path.is_file() for path in required) or not (SERVER / 'libraries').is_dir():
        raise ValueError('capture requires the installed Fabric runtime, mod, JDK and active model')
    (ROOT / 'build').mkdir(exist_ok=True)
    os.environ.update(NANO_SPECIES_TEST='1', NANO_LIFE_TEST='1')
    c = importlib.import_module('.capture', __package__) if __package__ else importlib.import_module('capture')
    suite = c.lab
    if not c.isolated or suite.parent != ROOT / 'build' or not suite.name.startswith('rebirth-'):
        raise ValueError('capture harness did not provision a disposable lab')
    for name in (*RUNTIME_FILES, 'mods', 'libraries'):
        (suite / name).unlink()
    for name in RUNTIME_FILES:
        shutil.copyfile(SERVER / name, suite / name)
    shutil.copytree(SERVER / 'libraries', suite / 'libraries')
    (suite / 'mods').mkdir()
    for name in ('fabric-api.jar', 'nano.jar'):
        shutil.copyfile(SERVER / 'mods' / name, suite / 'mods' / name)
    shutil.copyfile(SERVER / 'jepa/active.bin', suite / 'jepa/active.bin')
    return c, suite


def capture(sessions, port):
    c, suite = prepare_lab()
    model = (suite / 'jepa/active.bin').read_bytes()
    if len(model) != 62488 or model[:4] != b'NAN2':
        raise ValueError('capture requires the active planner model')
    version = struct.unpack_from('>q', model, 4)[0]
    expected_model = f'{version}/planner'
    digest = hashlib.sha256(model).hexdigest()
    print(f'Capture lab {suite}', file=sys.stderr, flush=True)
    results = []
    for seed, ticks in sessions:
        c.lab = lab = suite / f'seed-{seed}'
        lab.mkdir()
        for name in (*RUNTIME_FILES, 'mods', 'libraries'):
            (lab / name).symlink_to(suite / name)
        (lab / 'jepa').mkdir()
        weight = lab / 'jepa/active.bin'
        weight.write_bytes(model)
        (lab / 'jepa/settings.json').write_text(
            json.dumps(dict(mode='TEST', species=[], chance=0, workers=0)) + '\n')
        c.proc = None
        try:
            c.launch(seed, port)
            rows = run_scene(c, ticks, expected_model)
        finally:
            if c.proc is not None and c.proc.poll() is None:
                c.stop()
            elif hasattr(c, 'log'):
                c.log.close()
        recordings = list((lab / 'jepa/data').glob('*.jep'))
        if len(recordings) != 1 or weight.read_bytes() != model:
            raise ValueError(f'{lab}: expected one capture and the original active model')
        report = summarize(recordings[0], seed)
        if report['rows'] != rows:
            raise ValueError(f'{lab}: on-disk rows disagree with recorder stats')
        if re.search(r'joined the game|left the game|capture stopped:', (lab / f'{seed}.log').read_text()):
            raise ValueError(f'{lab}: player connection or recording failure in server log')
        report.update(ticks=ticks, dropped=0, model=expected_model, active_sha256=digest,
                      scenario='species-arena', actors=actor_manifest())
        (lab / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
        results.append(report)
    return results


def actor_manifest():
    return {species: dict(uuid=str(identity(species)), pose=pose, hunger=0, fatigue=0)
            for species, pose in SCENE.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    record = actions.add_parser('capture', help='record separate seeded worlds on loopback')
    record.add_argument('sessions', metavar='SEED:TICKS', nargs='+', type=seed_ticks)
    record.add_argument('--port', type=int, default=PORT)
    record.add_argument('--dry-run', action='store_true', help='describe the plan without launching Minecraft')
    offline = actions.add_parser('summarize', help='validate and summarize existing JEP2 captures')
    offline.add_argument('paths', type=Path, nargs='+')
    args = parser.parse_args()
    try:
        if args.action == 'summarize':
            result = [summarize(path) for path in args.paths]
            distinct_seeds([report['seed'] for report in result])
        else:
            distinct_seeds([seed for seed, _ in args.sessions])
            if not 1 <= args.port <= 65535:
                raise ValueError('port must be between 1 and 65535')
            if args.dry_run:
                result = dict(endpoint=f'127.0.0.1:{args.port}', output='build/',
                              sessions=[dict(seed=seed, ticks=ticks) for seed, ticks in args.sessions],
                              actors=actor_manifest())
            else:
                with redirect_stdout(sys.stderr):
                    result = capture(args.sessions, args.port)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
