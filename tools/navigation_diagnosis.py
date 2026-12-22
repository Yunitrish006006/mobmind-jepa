"""Trace vanilla navigation and JEPA using the 0.7.6 pillar field. No production mixins added."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from threading import Timer
import zipfile

from navigation_test import arena, herd_arena, spawn_herd, score_herd, query, COUNTERS
from scale_test import Bench, ROOT, prepare


def install(lab):
    classes = lab / 'trace-classes'
    mixin = next((lab / 'libraries/net/fabricmc/sponge-mixin').rglob('*.jar'))
    cp = f"{lab}/mods/nano.jar:{ROOT}/build/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*:{mixin}"
    subprocess.run([ROOT / 'tools/jdk/bin/javac', '--release', '25', '-proc:none', '-cp', cp,
                    '-d', classes, *sorted((ROOT / 'tests/navigation').glob('*.java'))], check=True)
    with zipfile.ZipFile(lab / 'mods/navtrace.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(
            schemaVersion=1, id='navtrace', version='1.0.0', environment='server',
            mixins=['navtrace.mixins.json'], entrypoints={'server': ['nano.NavigationTrace']})))
        jar.writestr('navtrace.mixins.json', json.dumps(dict(
            required=True, package='nano.trace', compatibilityLevel='JAVA_21',
            mixins=['GroundTraceMixin', 'PathTraceMixin'], injectors={'defaultRequire': 1})))
        for path in classes.rglob('*.class'):
            jar.write(path, str(path.relative_to(classes)))


def describe(values):
    return [round(f(values), 4) for f in (min, median, max)] if values else []


def summarize(data):
    requests = [q for r in data for q in r['requests']]
    main = [q for q in requests if not q['replay']]
    replay = [q for q in requests if q['replay']]
    home = [q for q in requests if q["home"]]

    def calls(items):
        return dict(total=len(items), ticks=dict(sorted(Counter(q['tick'] for q in items).items())),
                    airborne=sum(not q['grounded'] for q in items),
                    gate_denied=sum(q.get('allowed') is False for q in items),
                    searches=sum(q['searches'] for q in items),
                    null_path=sum('reachable' not in q for q in items),
                    partial=sum(q.get('reachable') is False for q in items),
                    reachable=sum(q.get('reachable') is True for q in items),
                    accepted=sum(q['accepted'] for q in items))
    passed = [r['firstPass'] for r in data if r['firstPass']]
    stats = {key: describe([r[key] for r in data])
             for key in ('advance', 'maxAdvance', 'maxSide', 'distance', 'airborne', 'contacts', 'following')}
    return dict(cows=len(data), crossed=len(passed), first_pass=describe(passed), ranges=stats,
                requests=calls(main), landing=calls(replay), home=calls(home), searches=sum(r['searches'] for r in data),
                suppressed=sum(r['suppressed'] for r in data),
                path_completed=sum(r['completed'] for r in data),
                active_stops=sum(r['stopActive'] for r in data), idle_stops=sum(r['stopIdle'] for r in data),
                stop_causes=dict(Counter(c for r in data for c in r['cancellations'])))


def trial(bench, lab, rows, layout, mode, seq):
    control = mode.removesuffix('_clear')
    distance = 14 if mode.endswith('_clear') else 22
    managed = control in ('off', 'on', 'landing', 'keep')
    bench.batch('jepa mode ' + ('full' if managed else 'test'))
    spawn_herd(bench, rows, layout, 'on' if control == 'on' else 'off', managed, distance)
    if distance == 14:
        bench.batch('tag @e[tag=herd] add clear_home')
    if control in ('landing', 'home_goal', 'keep'):
        bench.batch('tag @e[tag=herd] add ' + control)
    if control == 'keep':
        bench.batch('tag @e[tag=herd] add landing')
    count = len(layout) if managed else 0
    before = bench.stats(count)
    query(bench, 'navtrace begin', 'Trace started 100')
    t0 = bench.game_time()
    bench.sprint(79)
    elapsed = bench.game_time() - t0
    query(bench, 'navtrace end', 'Trace saved 100')
    after = bench.stats(count)
    passed = score_herd(bench, rows)
    path = lab / f'{seq}-{mode}.json'
    (lab / 'trace.json').replace(path)
    data = sorted(json.loads(path.read_text()), key=lambda r: r['uuid'])
    stats = summarize(data)
    stats.update(mode=mode, home_distance=distance, elapsed=elapsed, original_box=passed,
                 jepa={k: int(after[k]) - int(before[k]) for k in COUNTERS})
    print(json.dumps(stats), flush=True)
    if elapsed != 80 or len(data) != 100 or any(
            r['managed'] != managed or r['health'] != 10 or r['ticks'] != 80 for r in data):
        raise RuntimeError(f'Invalid trial {mode}: {Counter(r["ticks"] for r in data)}')
    if {(r['x'], r['z']) for r in data} != {(x+.5, z-1.25) for x, z in layout}:
        raise RuntimeError('Unexpected starting grid')
    if managed and stats['requests']['total'] != stats['jepa']['nav_paths']:
        raise RuntimeError('Trace and JEPA request counts differ')
    if control == 'home_goal' and any(not any(q['home'] for q in r['requests']) for r in data):
        raise RuntimeError('Missing home goal')
    return stats, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True, help='historical 0.7.6 JAR. For fixed targets run completion_test.py')
    args = parser.parse_args()
    lab = Path(tempfile.mkdtemp(prefix='nav-trace-', dir=ROOT / 'build'))
    print(lab, flush=True)
    prepare(lab, args.jar)
    install(lab)
    props = lab / 'server.properties'
    settings = dict(line.split('=', 1) for line in props.read_text().splitlines())
    settings.update({'server-ip': '127.0.0.1', 'server-port': '25578', 'white-list': 'true'})
    props.write_text(''.join(f'{key}={value}\n' for key, value in settings.items()))
    report = dict(jar_sha256=hashlib.sha256((lab / 'mods/nano.jar').read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  ranges='min, median, max', sample_columns='tick, dx, y, dz, onGround, collision, nextNode',
                  trials=[], examples={})
    command = [str(ROOT / 'tools/jdk/bin/java'), '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
    if (lab / 'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (lab / 'server.log').open('w', buffering=1) as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        bench = Bench(proc, log)
        watchdog = Timer(300, proc.kill)
        watchdog.start()
        try:
            arena(bench)
            rows, layout = herd_arena(bench)
            ids = None
            order = ['off', 'home_goal', 'on', 'landing', 'keep', 'free',
                     'off_clear', 'home_goal_clear', 'on_clear']
            for i, mode in enumerate(order + order[::-1]):
                stats, data = trial(bench, lab, rows, layout, mode, i)
                current = [(r['uuid'], r['x'], r['z']) for r in data]
                if ids is not None and current != ids:
                    raise RuntimeError('Unmatched cows')
                ids = current
                report['trials'].append(stats)
                report['examples'].setdefault(mode, data[0])
        finally:
            (lab / 'diagnosis.json').write_text(json.dumps(report, indent=2) + '\n')
            try:
                if proc.poll() is None:
                    bench.send('stop')
                out, _ = proc.communicate(timeout=30)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                proc.kill()
                out, _ = proc.communicate()
            finally:
                watchdog.cancel()
            log.write(out)
    return proc.returncode


if __name__ == '__main__':
    raise SystemExit(main())
