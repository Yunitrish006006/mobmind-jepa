"""Compare cache off/on in one isolated, frozen Fabric server using ABBA sprints."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

if __package__:
    from .scale_test import BLOCK, ROOT, SEED, WARMUP, Bench, prepare, summons, worker_delta
else:
    from scale_test import BLOCK, ROOT, SEED, WARMUP, Bench, prepare, summons, worker_delta


ORDER = ('off', 'on', 'on', 'off')
SETTINGS = dict(profile='AUTO', workers='1', budget='48', limit='96')
SECTION_COUNTERS = ('section_hits', 'section_misses', 'section_bypass', 'section_grows',
                    'spatial_mismatch', 'spatial_fallback')
COST_COUNTERS = ('spatial_cpu_ns', 'spatial_alloc_bytes')
JVM_FLAGS = ('-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2', '-Djepa.spatialMetrics=true')


def counter_delta(before, after, key):
    start, end = int(before[key]), int(after[key])
    if start < 0 or end < start:
        raise ValueError(f'Invalid counter {key}: {start} → {end}')
    return end - start


def measurement(mode, before, after, start, end, ticks, mspt):
    elapsed = end - start
    if elapsed < ticks or not math.isfinite(mspt) or mspt <= 0:
        raise ValueError('Invalid sprint timing')
    for stats in (before, after):
        if stats.get('spatial') != mode or stats.get('failures') != '0':
            raise ValueError('Unexpected spatial mode or inference failure')
    predictions = counter_delta(before, after, 'predictions')
    queries = counter_delta(before, after, 'spatial_queries')
    if not predictions or not queries:
        raise ValueError('No predictions or spatial queries in measurement window')
    spatial = {'spatial_queries': queries}
    normalized = dict(mspt=mspt, predictions_per_tick=predictions / elapsed,
                      spatial_queries_per_tick=queries / elapsed)
    if mode == 'on':
        spatial.update({key: counter_delta(before, after, key) for key in SECTION_COUNTERS})
        if spatial['spatial_mismatch'] or spatial['spatial_fallback']:
            raise ValueError('Spatial mismatch or fallback in measurement window')
        if not spatial['section_hits'] or not spatial['section_misses']:
            raise ValueError('No shared section hits or builds in measurement window')
    for key in COST_COUNTERS:
        unavailable = before[key] == after[key] == '-1'
        delta = None if unavailable else counter_delta(before, after, key)
        spatial[key] = delta
        normalized[key + '_per_query'] = None if unavailable else delta / queries
    return dict(mode=mode, start_tick=start, end_tick=end, elapsed_ticks=elapsed,
                predictions=predictions, spatial_delta=spatial,
                worker_delta=worker_delta(before, after), **normalized)


def comparison(windows):
    if tuple(window['mode'] for window in windows) != ORDER:
        raise ValueError('Expected four ABBA windows')
    if any(left['end_tick'] != right['start_tick'] for left, right in zip(windows, windows[1:])):
        raise ValueError('Game ticks advanced between measurement windows')
    result = {}
    metrics = ('mspt', 'predictions_per_tick', 'spatial_queries_per_tick',
               *(key + '_per_query' for key in COST_COUNTERS))
    for metric in metrics:
        off_first, on_second, on_third, off_last = values = [window[metric] for window in windows]
        if all(value is None for value in values):
            result[metric] = None
            continue
        if any(value is None or not math.isfinite(value) or value < 0 for value in values):
            raise ValueError(f'Inconsistent measurement of {metric}')
        first = on_second / off_first if off_first else None
        second = on_third / off_last if off_last else None
        # Equal weighting of the off→on and on→off pairs on the log scale
        # cancels a linear time trend there. Zero costs still have raw evidence.
        ratio = math.sqrt(first * second) if first is not None and second is not None else None
        symmetric = (200 * (ratio - 1) / (ratio + 1) if ratio is not None and ratio > 0 else None)
        result[metric] = dict(on_over_off=[first, second], geometric_on_over_off=ratio,
                              symmetric_change_percent=symmetric)
    return result


def inspect(bench, count):
    bench.send('jepa inspect')
    decisions = {}
    for line in bench.proc.stdout:
        bench.log.write(line)
        if '[JEPA] inspect ' in line:
            break
        if '[JEPA] id=' in line:
            fields = dict(re.findall(r'(\w+)=(\S+)', line))
            if fields['memory_mode'] != 'off':
                raise ValueError('Actor memory is enabled')
            decisions[fields['id']] = int(fields['decisions'])
    else:
        raise RuntimeError('Server exited before actor inspection ended')
    if len(decisions) != count:
        raise ValueError('Expected all benchmark actors in the same loaded arena')
    return decisions


def run(bench, count, ticks):
    bench.wait('Done (')
    bench.batch('gamerule minecraft:spawn_mobs false', 'forceload add -80 -80 79 79')
    for _ in range(50):
        bench.sprint(200)
        bench.send('execute if loaded -70 190 -70 if loaded 70 190 70 '
                   'if loaded -70 190 70 if loaded 70 190 -70 run say spatial_arena_loaded',
                   'say spatial_check_load')
        ready = False
        for line in bench.proc.stdout:
            bench.log.write(line)
            if 'spatial_check_load' in line:
                break
            ready |= 'spatial_arena_loaded' in line
        if ready:
            break
    else:
        raise RuntimeError('Arena chunks never loaded')
    bench.sprint(500)
    bench.batch('tick freeze', 'time set noon', 'kill @e[type=!player]',
                'fill -51 189 -51 51 189 51 stone',
                'fill -51 190 -51 51 193 -51 glass', 'fill -51 190 51 51 193 51 glass',
                'fill -51 190 -50 -51 193 50 glass', 'fill 51 190 -50 51 193 50 glass',
                'jepa memory off', 'jepa performance auto', 'jepa performance budget 48',
                'jepa performance workers 1', 'jepa performance limit 96')
    bench.expected.update(SETTINGS)
    bench.expected['model'] = bench.stats(0)['model']
    commands = iter(summons())
    for _ in range(count // 20):
        bench.batch(*(next(commands) for _ in range(20)))

    def select(mode):
        bench.batch('jepa performance spatial ' + mode)
        bench.expected['spatial'] = mode
        return bench.stats(count)

    for mode in ('off', 'on'):
        select(mode)
        bench.sprint(WARMUP)
        bench.stats(count)
    original = inspect(bench, count)
    windows = []
    for mode in ORDER:
        before = select(mode)
        start = bench.game_time()
        mspt = bench.sprint(ticks)
        end = bench.game_time()
        after = bench.stats(count)
        windows.append(measurement(mode, before, after, start, end, ticks, mspt))
        print(mode, mspt, 'MSPT', flush=True)
    final = inspect(bench, count)
    if final.keys() != original.keys() or any(final[key] <= original[key] for key in original):
        raise ValueError('Actor identities changed or some actors never made a decision')
    return dict(windows=windows, paired=comparison(windows),
                minimum_actor_decisions=min(final[key] - original[key] for key in original))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=ROOT / 'build/nano.jar')
    parser.add_argument('--actors', type=int, choices=(100, 300, 600, 1000), default=600)
    parser.add_argument('--ticks', type=int, default=BLOCK)
    args = parser.parse_args()
    if args.ticks < BLOCK:
        parser.error(f'Use at least {BLOCK} ticks per window')
    build = ROOT / 'build'
    build.mkdir(exist_ok=True)
    output = build / f'spatial-benchmark-{args.actors}.json'
    with tempfile.TemporaryDirectory(prefix='spatial-', dir=build) as local:
        lab = Path(local)
        prepare(lab, args.jar)
        (lab / 'mods/workspace_proxy.jar').unlink(missing_ok=True)
        with (lab / 'server.properties').open('a') as properties:
            properties.write('white-list=true\n')
        jar = lab / 'mods/nano.jar'
        with zipfile.ZipFile(jar) as archive:
            version = json.loads(archive.read('fabric.mod.json'))['version']
        report = dict(version=version, jar_sha256=hashlib.sha256(jar.read_bytes()).hexdigest(),
                      model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                      actors=args.actors, seed=SEED, players=0, memory='off', mode='FULL',
                      effective=SETTINGS, jvm_flags=JVM_FLAGS, ticks_per_window=args.ticks,
                      warmup_ticks_per_mode=WARMUP, order=ORDER,
                      scene='50% cow, 50% villager, ordinary summons in the scale_test arena')
        command = [str(ROOT / 'tools/jdk/bin/java'), *JVM_FLAGS,
                   '-jar', 'fabric-server-launch.jar', 'nogui']
        with (lab / 'server.log').open('w') as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True,
        ) as proc:
            bench = Bench(proc, log)
            try:
                report.update(run(bench, args.actors, args.ticks))
            finally:
                if proc.poll() is None:
                    bench.send('stop')
                for line in proc.stdout:
                    log.write(line)
            if proc.wait() != 0:
                raise RuntimeError('Unexpected server exit')
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(output)


if __name__ == '__main__':
    main()
