"""Timed, goal-aware 100-cow completion trials on an isolated Fabric server."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from threading import Timer
import zipfile

from navigation_test import query, spawn_herd
from scale_test import Bench, ROOT, prepare

ROWS = range(-135, 136, 30)
LAYOUT = [(x, z) for z in ROWS for x in range(-54, 55, 12)]
# Inclusive block coordinates relative to the first pillar; start=(.5,-1.25).
BARRIERS = {
    'flat': [], 'pillar': [(0, 0, 0, 0)], 'long': [(0, 0, 0, 0)],
    'multiple': [(0, 0, 0, 0), (0, 4, 0, 4), (0, 8, 0, 8)],
    'maze': [(-5, 1, 1, 1), (-1, 5, 5, 5), (-5, 9, 1, 9)],
    'slope': [], 'water': [],
}
LIMIT = 600
MODES = ('vanilla', 'off', 'on')


def shortest(case, length):
    # Horizontal visibility graph for a .9-wide square. Walking along the
    # boundary is legal; a segment through a rectangle's interior is not.
    boxes = [(x-.45, z-.45, u+1.45, v+1.45) for x, z, u, v in BARRIERS[case]]
    def clear(a, b):
        for box in boxes:
            lo, hi = 0., 1.
            for axis in (0, 1):
                delta = b[axis]-a[axis]
                if not delta:
                    if not box[axis] < a[axis] < box[axis+2]:
                        hi = lo
                        break
                    continue
                s, t = sorted((box[j]-a[axis])/delta for j in (axis, axis+2))
                lo, hi = max(lo, s), min(hi, t)
            if lo+1e-10 < hi:
                return False
        return True
    start, end = (.5, -1.25), (.5, length-1.25)
    points = {start, end}
    for x, z, u, v in boxes:
        points.update((i, j) for i in (x, u) for j in (z, v) if -4.55 <= i <= 5.55)
    dist = dict.fromkeys(points, math.inf)
    dist[start] = 0
    while points:
        a = min(points, key=dist.get)
        if a == end:
            # The last segment has over one block of level, clear approach.
            return dist[end]-1
        points.remove(a)
        for b in points:
            if clear(a, b):
                dist[b] = min(dist[b], dist[a]+math.dist(a, b))


def install(lab):
    classes = lab / 'probe'
    mixin = next((lab / 'libraries/net/fabricmc/sponge-mixin').rglob('*.jar'))
    cp = f"{lab}/mods/nano.jar:{ROOT}/build/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*:{mixin}"
    subprocess.run([ROOT / 'tools/jdk/bin/javac', '--release', '25', '-proc:none', '-cp', cp,
                    '-d', classes, *sorted((ROOT / 'tests/completion').glob('*.java'))], check=True)
    with zipfile.ZipFile(lab / 'mods/completion.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(
            schemaVersion=1, id='completion', version='1.0.0', environment='server',
            mixins=['completion.mixins.json'], entrypoints={'server': ['nano.TaskProbe']})))
        jar.writestr('completion.mixins.json', json.dumps(dict(
            required=True, package='nano.completion', compatibilityLevel='JAVA_21',
            mixins=['StepTimer'], injectors={'defaultRequire': 1})))
        for path in classes.rglob('*.class'):
            jar.write(path, str(path.relative_to(classes)))


def arena(b):
    b.wait('Done (')
    b.batch('tick freeze', 'gamerule minecraft:spawn_mobs false', 'forceload add -64 -144 63 175',
            'jepa performance full', 'jepa performance workers 0', 'jepa memory off',
            'jepa rebirth chance 0', 'time set noon')
    b.expected.update(profile='FULL', workers='0')
    b.sprint(1000)
    b.batch('kill @e[type=!player]', *(f'fill -60 189 {z-4} 60 189 {z+25} stone' for z in ROWS))
    b.batch(*(f'fill {x} 190 -139 {x} 193 161 stone' for x in range(-60, 61, 12)))
    b.batch(*(f'fill -60 190 {z} 60 193 {z} stone' for z in range(-139, 162, 30)))
    query(b, 'execute if block -60 189 -139 stone if block 60 193 161 stone run say lanes_ok', 'lanes_ok')


def terrain(b, case, reset=False):
    # Restore only edited cells between cases, leaving lane dividers intact.
    blocks = [(x, 190, z, u, 192, v, 'stone') for x,z,u,v in BARRIERS[case]]
    if case == 'water':
        # Support every source block. The arena floats above the flat world.
        if not reset:
            b.batch(*(f'fill -60 188 {z+2} 60 188 {z+6} stone' for z in ROWS))
            checks = ' '.join(f'if block -59 188 {z+2} stone if block 59 188 {z+6} stone' for z in ROWS)
            query(b, 'execute ' + checks + ' run say bed_ok', 'bed_ok')
        blocks = [(-5,189,2,5,189,6,'water')]
    if case == 'slope':
        blocks = [(-5,190,2,5,190,9,'stone'), (-5,191,4,5,191,7,'stone')]
    if not blocks:
        return
    for z in ROWS:
        commands = []
        for x, row in LAYOUT:
            if row != z:
                continue
            for i,y,j,u,h,v,kind in blocks:
                if reset:
                    kind = 'stone' if y == 189 else 'air'
                commands.append(f'fill {x+i} {y} {z+j} {x+u} {h} {z+v} {kind}')
        b.batch(*commands)
    b.sprint(15)
    checks = [f'if block {-54+x} {y} {-135+z} ' + (('stone' if y == 189 else 'air') if reset else kind)
              for x,y,z,_,_,_,kind in blocks]
    query(b, 'execute ' + ' '.join(checks) + ' run say terrain_ok', 'terrain_ok')


def summarize(data, optimum):
    arrivals = [r for r in data if r['arrival']]
    cpu = sum(r['cpu'] for r in data)/1e6
    def middle(values):
        return round(median(values), 4) if values else None
    return dict(count=len(data), near=sum(bool(r['near']) for r in data), arrived=len(arrivals),
                goals=dict(Counter(r['arrivalGoal'] for r in arrivals)),
                ever_return=sum(bool(r['firstReturn']) for r in data),
                near_tick=middle([r['near'] for r in data if r['near']]),
                arrival_tick=middle([r['arrival'] for r in arrivals]),
                path=middle([r['path'] for r in arrivals]),
                efficiency=middle([optimum/r['path'] for r in arrivals]),
                closest=middle([r['closest'] for r in data]),
                cpu_ms=round(cpu, 4), cpu_ms_per_attempt=round(cpu/len(data), 4),
                cpu_ms_per_success=round(cpu/len(arrivals), 4) if arrivals else None,
                damaged=sum(r['health']<10 for r in data))


def trial(b, lab, case, mode, seq, ticks):
    managed = mode in ('off', 'on')
    length = 22 if case == 'long' else 14
    b.batch('jepa mode ' + ('full' if managed else 'test'))
    spawn_herd(b, ROWS, LAYOUT, 'on' if mode == 'on' else 'off', managed, length)
    if mode == 'exact':
        b.batch('tag @e[tag=herd] add exact_home')
    count = len(LAYOUT) if managed else 0
    b.stats(count)
    query(b, f'completionprobe run{length}', 'Completion started 100')
    t0 = b.game_time()
    b.sprint(ticks-1)
    elapsed = b.game_time()-t0
    query(b, 'completionprobe end', 'Completion saved 100')
    b.stats(count)
    saved = lab / f'{seq}-{case}-{mode}.json'
    (lab / 'tasks.json').replace(saved)
    data = sorted(json.loads(saved.read_text()), key=lambda r:r['uuid'])
    optimum = shortest(case, length)
    if elapsed != ticks or len(data)!=100 or len({r['uuid'] for r in data})!=100:
        raise RuntimeError(f'Bad population or duration: {len(data)}, {elapsed}')
    for r in data:
        if (r['ticks']!=ticks or r['steps']!=(r['arrival'] or ticks) or r['cpu']<=0
            or (r['arrival'] and (not r['near'] or r['path']+.0001<optimum))):
            raise RuntimeError(f'Invalid samples: {r}')
    row = dict(case=case, mode=mode, length=length, ticks=ticks, shortest=round(optimum, 5),
               **summarize(data, optimum))
    print(seq, json.dumps(row), flush=True)
    return row, [r['uuid'] for r in data]


def run(b, lab, report, modes):
    arena(b)
    reference = None
    for i, mode in enumerate(modes):
        _, reference = trial(b, lab, 'flat', mode, -3+i, 150)
    for case in BARRIERS:
        b.batch('kill @e[tag=herd]')
        b.sprint(25)
        terrain(b, case)
        for mode in modes + modes[::-1]:
            result, ids = trial(b, lab, case, mode, len(report['trials']), LIMIT)
            if ids != reference:
                raise RuntimeError('Unmatched identifiers')
            report['trials'].append(result)
        b.batch('kill @e[tag=herd]')
        b.sprint(25)
        terrain(b, case, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=ROOT / 'build/nano.jar')
    parser.add_argument('--exact', action='store_true', help='run the additional zero-tolerance vanilla control')
    args = parser.parse_args()
    lab = Path(tempfile.mkdtemp(prefix='completion-', dir=ROOT / 'build'))
    print(lab, flush=True)
    prepare(lab, args.jar)
    install(lab)
    props = lab / 'server.properties'
    settings = dict(line.split('=', 1) for line in props.read_text().splitlines())
    settings.update({'server-ip': '127.0.0.1', 'server-port': '25582', 'white-list': 'true'})
    props.write_text(''.join(f'{key}={value}\n' for key, value in settings.items()))
    report = dict(jar_sha256=hashlib.sha256((lab / 'mods/nano.jar').read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  cpu='server thread serverAiStep ns through arrival or deadline', trials=[])
    command = [str(ROOT / 'tools/jdk/bin/java'), '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
    if (lab / 'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (lab / 'server.log').open('w', buffering=1) as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        bench = Bench(proc, log)
        watchdog = Timer(900, proc.kill)
        watchdog.start()
        try:
            run(bench, lab, report, ('exact',) if args.exact else MODES)
        finally:
            (lab / 'completion.json').write_text(json.dumps(report, indent=2) + '\n')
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
