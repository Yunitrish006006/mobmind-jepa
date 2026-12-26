"""Exercise real managed mobs one species at a time on an isolated 26.4 server.

Run once per JAR with --jar PATH --label NAME. Version 0.9.1 is the control:
only cows and villagers use indexed nearby queries there. No probe mod is used.
"""
import argparse
from hashlib import sha256
import json
import math
from statistics import median
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Timer
import zipfile

if __package__:
    from .scale_test import BLOCK, COUNTERS, REPEATS, ROOT, SEED, WARMUP, Bench, prepare
    from .spatial_benchmark import counter_delta
else:
    from scale_test import BLOCK, COUNTERS, REPEATS, ROOT, SEED, WARMUP, Bench, prepare
    from spatial_benchmark import counter_delta


OUTPUT = ROOT / 'build/core092/coverage'
SPECIES = ('cow', 'villager', 'wolf', 'zombie', 'slime', 'bat')
GRID = range(-10, 11, 4)
COUNT = len(GRID) ** 2
MODES = ('verify', 'auto')
MIXED_GRID = range(-9, 10, 2)
ROOMS = dict(zip(SPECIES, ((x, z) for z in (-24, 24) for x in (-48, 0, 48))))
MIXED_COUNT = len(SPECIES) * len(MIXED_GRID) ** 2
LIVE_SECONDS = 20
SETTINGS = dict(profile='AUTO', budget='48', workers='1', limit='96', social='off', failures='0')
SPATIAL = ('spatial_queries', 'spatial_vision', 'spatial_push', 'spatial_collision',
           'spatial_indexed', 'spatial_checked', 'spatial_mismatch', 'spatial_fallback',
           'section_hits', 'section_misses', 'section_bypass')
FLAGS = ('-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2', '-Djepa.social=off',
         '-Djepa.spatialCache=verify')


def summons(kind, grid=GRID, center=(0, 0)):
    # Tiny slimes do not split when the group is removed. Start bats in flight.
    extra = dict(slime=',Size:0', bat=',BatFlags:0b,NoGravity:1b', zombie=',IsBaby:0b').get(kind, '')
    height = 193 if kind == 'bat' else 190
    for row, z in enumerate(grid):
        for col, x in enumerate(grid):
            i = row * len(grid) + col
            yield (f'summon {kind} {center[0]+x+.5} {height} {center[1]+z+.5} '
                   f'{{UUID:[I;{SEED + len(grid)},{SPECIES.index(kind) + 1},{row},{col}],'
                   f'PersistenceRequired:1b,Tags:["spatial_trial"],Rotation:[{i*67%360}f,0f]{extra}}}')


def inspect(bench, kinds, count):
    bench.send('jepa inspect')
    decisions = {kind: {} for kind in kinds}
    ids = set()
    for line in bench.proc.stdout:
        bench.log.write(line)
        if '[JEPA] inspect actors=' in line:
            if (any(len(group) != count for group in decisions.values())
                    or int(re.search(r'actors=(\d+)', line)[1]) != len(ids)):
                raise ValueError('Incomplete species inspection')
            return decisions
        if '[JEPA] id=' in line:
            actor = dict(re.findall(r'(\w+)=(\S+)', line))
            key = int(actor['id'])
            kind = actor['species']
            if (key in ids or kind not in decisions or actor['manual'] != 'false'
                    or actor['memory_mode'] != 'off' or int(actor['damage']) != 0):
                raise ValueError(f'Unexpected {kind} actor: {line}')
            ids.add(key)
            decisions[kind][key] = int(actor['decisions'])
    raise RuntimeError('Server exited during inspection')


def decision_delta(first, last):
    if not first or first.keys() != last.keys():
        raise ValueError('Actor identities changed')
    decisions = [counter_delta(first, last, key) for key in first]
    if min(decisions) == 0:
        raise ValueError('Inactive actor')
    return dict(actors=len(first), minimum_actor_decisions=min(decisions),
                total_decisions=sum(decisions))


def measurement(kind, mode, version, before, after, ticks):
    if kind not in (*SPECIES, 'mixed') or mode not in MODES or ticks < BLOCK:
        raise ValueError('Invalid species, mode or elapsed ticks')
    count = MIXED_COUNT if kind == 'mixed' else COUNT
    for stats in (before, after):
        if (stats['spatial'] != mode or int(stats['actors']) != count
                or any(stats[key] != value for key, value in SETTINGS.items())
                or stats['model'] != before['model'] or not stats['model'].endswith('/planner')):
            raise ValueError('Unexpected settings, model, actor count or inference failure')
        queries = int(stats['spatial_queries'])
        if (int(stats['spatial_mismatch']) or int(stats['spatial_fallback'])
                or int(stats['spatial_checked']) != (queries if mode == 'verify' else 0)):
            raise ValueError(f'Incomplete or failed spatial verification for {kind}')
    delta = {key: counter_delta(before, after, key) for key in (*SPATIAL, 'predictions', *COUNTERS)}
    vision, push, collision = (delta['spatial_' + name] for name in ('vision', 'push', 'collision'))
    nearby = version != '0.9.1' or kind in ('cow', 'villager', 'mixed')
    # 26.4 Bat.pushEntities() is empty. Flying still performs movement collisions.
    if (bool(vision) != (mode == 'verify') or bool(push) != (nearby and kind != 'bat')
            or bool(collision) != nearby or delta['spatial_indexed'] != push + collision
            or delta['spatial_queries'] != vision + push + collision
            or (delta['spatial_queries'] and not (delta['section_hits'] and delta['section_misses']))
            or delta['section_bypass'] or not delta['predictions']):
        raise ValueError(f'Unexpected {kind} {mode} coverage: {delta}')
    return dict(elapsed_ticks=ticks, delta=delta, predictions_per_tick=delta['predictions'] / ticks)


def check_scene(bench, centers):
    checks = ['unless entity @e[tag=!spatial_trial]']
    for x, z in centers:
        checks += [f'if block {x} 189 {z} stone', f'if block {x} 198 {z} stone']
    bench.send('execute ' + ' '.join(checks) + ' run say spatial_isolated', 'jepa mode')
    isolated = False
    for line in bench.proc.stdout:
        bench.log.write(line)
        isolated |= 'spatial_isolated' in line
        if '[JEPA] mode=' in line:
            if not isolated or 'mode=FULL chance=0% pending=0' not in line:
                raise ValueError('Uncontrolled arena or management mode')
            return int(re.search(r'deaths=(\d+)', line)[1])
    raise RuntimeError('Server exited during scene check')


def reset(bench):
    bench.batch('kill @e[type=!player]')
    bench.sprint(25)
    bench.batch('kill @e[type=!player]', 'time set midnight')
    bench.stats(0)


def mixed(bench, version):
    reset(bench)
    bench.batch('fill -16 189 -16 16 198 16 air',
                *(f'fill {x-14} 189 {z-14} {x+14} 198 {z+14} stone hollow'
                  for x, z in ROOMS.values()))
    deaths = check_scene(bench, ROOMS.values())
    for kind, center in ROOMS.items():
        commands = list(summons(kind, MIXED_GRID, center))
        for i in range(0, len(commands), 20):
            bench.batch(*commands[i:i+20])
    bench.stats(MIXED_COUNT)
    bench.sprint(WARMUP)
    first = inspect(bench, SPECIES, len(MIXED_GRID) ** 2)
    samples = []
    for _ in range(REPEATS):
        before = bench.stats(MIXED_COUNT)
        start = bench.game_time()
        mspt = bench.sprint(BLOCK)
        elapsed = bench.game_time() - start
        after = bench.stats(MIXED_COUNT)
        if not math.isfinite(mspt) or mspt <= 0:
            raise ValueError('Invalid mixed sprint timing')
        row = measurement('mixed', 'auto', version, before, after, elapsed)
        last = inspect(bench, SPECIES, len(MIXED_GRID) ** 2)
        row.update(mspt=mspt, species={s: decision_delta(first[s], last[s]) for s in SPECIES})
        samples.append(row)
        first = last
        print('mixed sprint', mspt, 'MSPT', flush=True)
    live = bench.realtime(MIXED_COUNT, LIVE_SECONDS)
    bench.batch('tick freeze')
    last = inspect(bench, SPECIES, len(MIXED_GRID) ** 2)
    live.update(measurement('mixed', 'auto', version, live['initial_stats'], live['final_stats'],
                            live['elapsed_ticks']))
    # Bench.realtime includes a two second settling period before the timed interval.
    live['species_including_settle'] = {s: decision_delta(first[s], last[s]) for s in SPECIES}
    if check_scene(bench, ROOMS.values()) != deaths:
        raise ValueError('Deaths in mixed arena')
    return dict(actors=MIXED_COUNT, centers=ROOMS, deaths=0, samples=samples,
                median_mspt=median(s['mspt'] for s in samples), realtime=live)


def run(bench, version):
    bench.wait('Done (')
    bench.batch('tick freeze', 'gamerule minecraft:spawn_mobs false',
                'gamerule minecraft:random_tick_speed 0', 'forceload add -80 -80 79 79')
    bench.sprint(800)
    bench.batch('fill -16 189 -16 16 198 16 stone hollow', 'jepa memory off')
    bench.expected.update(SETTINGS)
    results = {}
    for kind in SPECIES:
        reset(bench)
        deaths = check_scene(bench, [(0, 0)])
        bench.batch('jepa performance spatial verify')
        bench.expected['spatial'] = 'verify'
        bench.expected['model'] = bench.stats(0)['model']
        bench.batch(*summons(kind))
        bench.stats(COUNT)
        bench.sprint(WARMUP)
        results[kind] = {}
        first = inspect(bench, [kind], COUNT)[kind]
        for mode in MODES:
            if mode != 'verify':
                bench.batch('jepa performance spatial ' + mode)
                bench.expected['spatial'] = mode
            before = bench.stats(COUNT)
            start = bench.game_time()
            bench.sprint(BLOCK)
            elapsed = bench.game_time() - start
            after = bench.stats(COUNT)
            last = inspect(bench, [kind], COUNT)[kind]
            row = measurement(kind, mode, version, before, after, elapsed)
            row.update(decision_delta(first, last))
            results[kind][mode] = row
            print(kind, mode, row, flush=True)
            first = last
        if check_scene(bench, [(0, 0)]) != deaths:
            raise ValueError(f'Deaths in {kind} arena')
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.label):
        parser.error('Use an alphanumeric label with optional underscores or dashes')
    OUTPUT.mkdir(parents=True, exist_ok=True)
    output = OUTPUT / f'{args.label}.json'
    if output.exists():
        parser.error(f'Choose a fresh label, {output} already exists')
    with tempfile.TemporaryDirectory(prefix='lab-', dir=OUTPUT) as tmp:
        lab = Path(tmp)
        prepare(lab, args.jar)
        (lab / 'mods/workspace_proxy.jar').unlink(missing_ok=True)
        jar = lab / 'mods/nano.jar'
        with zipfile.ZipFile(jar) as archive:
            version = json.loads(archive.read('fabric.mod.json'))['version']
        props = lab / 'server.properties'
        props.write_text(props.read_text().replace('difficulty=peaceful', 'difficulty=normal')
                         + 'white-list=true\n')
        config = dict(mode='FULL', species=[kind.upper() for kind in SPECIES], chance=0,
                      profile='AUTO', workers=1, limit=96, budget=48, memory='OFF')
        (lab / 'jepa/settings.json').write_text(json.dumps(config))
        report = dict(version=version, jar_sha256=sha256(jar.read_bytes()).hexdigest(),
                      model_sha256=sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                      fabric_api_sha256=sha256((lab / 'mods/fabric-api.jar').read_bytes()).hexdigest(),
                      config=config, jvm_flags=FLAGS, seed=SEED, settings=SETTINGS,
                      scene='One species at a time, normal difficulty, midnight, closed stone room',
                      bat='Vanilla Bat.pushEntities is empty. Movement collisions are separate.',
                      actors_per_species=COUNT, warmup_ticks=WARMUP, ticks_per_mode=BLOCK, modes=MODES)
        command = [ROOT / 'tools/jdk/bin/java', *FLAGS, '-Djava.io.tmpdir=' + tmp,
                   '-jar', 'fabric-server-launch.jar', 'nogui']
        with output.with_suffix('.log').open('x', buffering=1) as log, subprocess.Popen(
                command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True) as proc:
            timer = Timer(360, proc.kill)
            timer.start()
            bench = Bench(proc, log)
            try:
                report['species'] = run(bench, version)
                report['mixed'] = mixed(bench, version)
                report['model'] = bench.expected['model']
            finally:
                try:
                    if proc.poll() is None:
                        bench.send('stop')
                    for line in proc.stdout:
                        log.write(line)
                    proc.wait()
                finally:
                    timer.cancel()
            if proc.returncode:
                raise RuntimeError(f'Server failed, see {log.name}')
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print('PASS', output)


if __name__ == '__main__':
    main()
