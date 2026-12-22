"""Historical 0.7.6 home motivation experiment. For navigation use completion_test.py.

Run python3 tools/navigation_test.py --jar build/v076.jar. The configured
server, bundled Java, and accepted EULA used by scale_test.py are required.
The JSON report and server log are kept under build/navigation-*.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Timer

from perception_test import install_probe
from scale_test import Bench, ROOT, prepare

PORT = 25576
TICKS = 100
SAMPLE_TICKS = 10
HOME_Z = 24.5
START = (0.5, 190.0, 1.75)
COW = '@e[type=cow,tag=navigation_trial,limit=1]'
UUID = '[I;7601,1,0,1]'
COUNTERS = ('nav_paths', 'nav_steers', 'nav_completed', 'nav_aborts', 'terrain_hits', 'terrain_misses')


def query(bench, command, token):
    bench.send(command, 'say navigation_checked')
    response = None
    for line in bench.proc.stdout:
        bench.log.write(line)
        if 'navigation_checked' in line:
            if response is None:
                raise RuntimeError(f'No {token} response to {command}')
            return response
        if token in line:
            response = line.rstrip().split(token, 1)[1]
    raise RuntimeError(f'Server exited during {command}')


def snapshot(bench):
    raw = query(bench, f'data get entity {COW} Pos', 'has the following entity data: ')
    position = [float(value.strip().removesuffix('d')) for value in raw.strip('[]').split(',')]
    raw = query(bench, f'execute as {COW} run jepa inspect', '[JEPA] id=')
    state = dict(re.findall(r'(\w+)=(\S+)', raw))
    return dict(position=position, goal=state['goal'], damage=int(state['damage']),
                health=float(state['hp']), decisions=int(state['decisions']),
                memory=state['memory_mode'], steering=state['steering'] == 'true')


def arena(bench):
    bench.wait('Done (')
    bench.batch('tick freeze', 'gamerule minecraft:spawn_mobs false',
                'forceload add -16 -16 15 31', 'jepa mode full',
                'jepa performance full', 'jepa performance workers 0',
                'jepa memory off', 'jepa rebirth chance 0', 'time set noon')
    bench.expected.update(profile='FULL', workers='0')
    bench.sprint(620)
    bench.batch('kill @e[type=!player]', 'fill -5 189 -4 5 189 28 stone',
                'fill -5 190 -4 -5 192 28 stone', 'fill 5 190 -4 5 192 28 stone',
                'fill -4 190 -4 4 192 -4 stone', 'fill -4 190 28 4 192 28 stone')
    query(bench, 'execute if block 0 189 24 stone if block 0 189 2 stone '
          'if block -5 192 3 stone if block 5 192 3 stone run say navigation_arena_ready',
          'navigation_arena_ready')


def run_trial(bench, row):
    case, mode = row['case'], row['navigation']
    start = (0.5, 190.0, 2.5) if case == 'near' else START
    bench.batch(f'kill {COW}')
    bench.sprint(25)
    bench.batch('kill @e[type=item]', 'fill -4 190 3 4 192 3 air',
                f'jepa performance navigation {mode}')
    bench.expected['navigation'] = mode
    bench.stats(0)
    span = 4 if case == 'closed' else 0
    bench.batch(f'fill {-span} 190 3 {span} 191 3 stone')
    edge = 'stone' if case == 'closed' else 'air'
    query(bench, f'execute if block 0 190 3 stone if block 0 191 3 stone '
          f'if block -4 191 3 {edge} if block 4 191 3 {edge} run say navigation_wall_ready',
          'navigation_wall_ready')
    # ENTITY_LOAD constructs the brain and captures home at the summon point.
    # Confirm registration before teleporting in the same frozen state.
    bench.batch(f'summon cow 0.5 190 {HOME_Z} {{UUID:{UUID},Tags:["navigation_trial"],'
                'PersistenceRequired:1b,OnGround:1b,Rotation:[0f,0f]}')
    bench.stats(1)
    bench.batch(f'tp {COW} {" ".join(map(str, start))} 0 0',
                f'execute as {COW} run jepa needs 0 0')
    first = snapshot(bench)
    row['samples'] = [dict(tick=0, **first)]
    if tuple(first['position']) != start or first['decisions'] or first['memory'] != 'off':
        raise RuntimeError(f'Unexpected initial cow state: {first}')
    before = bench.stats(1)
    t0 = bench.game_time()
    for tick in range(0, TICKS, SAMPLE_TICKS):
        if tick == 20 and case == 'changed':
            bench.batch('fill -4 190 3 4 191 3 stone')
            query(bench, 'execute if block 1 191 3 stone if block -1 191 3 stone '
                  'run say navigation_sealed', 'navigation_sealed')
        bench.sprint(SAMPLE_TICKS - 1)  # frozen 26.4 advances one final tick after the sprint
        elapsed = bench.game_time() - t0
        row['samples'].append(dict(tick=elapsed, **snapshot(bench)))
    after = bench.stats(1)
    samples = row['samples']
    row.update(elapsed_ticks=samples[-1]['tick'],
               first_crossing=next((sample['tick'] for sample in samples if sample['position'][2] >= 4.5), None),
               max_forward=max(sample['position'][2] - start[2] for sample in samples),
               max_lateral=max(abs(sample['position'][0] - start[0]) for sample in samples),
               damage=max(sample['damage'] for sample in samples),
               health_lost=first['health'] - min(sample['health'] for sample in samples),
               counter_delta={key: int(after[key]) - int(before[key]) for key in COUNTERS})
    row['valid'] = (samples[-1]['decisions'] > 0 and any(sample['goal'] == 'return' for sample in samples)
                    and row['damage'] == row['health_lost'] == 0
                    and all(value >= 0 for value in row['counter_delta'].values()))
    print(case, mode, 'crossing', row['first_crossing'], 'forward', round(row['max_forward'], 3),
          'damage', row['damage'], row['counter_delta'], flush=True)


def compare(off, on):
    old, new = off['counter_delta'], on['counter_delta']
    checks = dict(valid_trials=off['valid'] and on['valid'],
                  same_duration=off['elapsed_ticks'] == on['elapsed_ticks'] == TICKS,
                  off_unused=all(old[key] == 0 for key in ('nav_steers', 'nav_completed', 'nav_aborts', 'terrain_hits', 'terrain_misses')),
                  terrain_sampled=new['terrain_misses'] > 0)
    if on['case'] == 'changed':
        samples = {s['tick']: s for s in on['samples']}
        checks.update(started=samples[20]['steering'], cancelled=not samples[30]['steering'],
                      aborted=new['nav_aborts'] == new['nav_steers'] == 1 and not new['nav_completed'],
                      blocked=on['first_crossing'] is None and off['first_crossing'] is None)
    elif on['case'] != 'closed':
        crossing = on['first_crossing']
        checks.update(steered=new['nav_steers'] == new['nav_completed'] == 1, fewer_paths=new['nav_paths'] < old['nav_paths'],
                      no_crossing_regression=crossing is not None and
                      (off['first_crossing'] is None or crossing <= off['first_crossing']))
    else:
        checks.update(blocked=off['first_crossing'] is None and on['first_crossing'] is None,
                      no_steer=new['nav_steers'] == 0, native_fallback=new['nav_paths'] == old['nav_paths'] > 0)
    return checks


def herd_arena(bench):
    # Matched 10x10 field of pillars. Commands and entity replacement are
    # outside each timed window.
    rows = list(range(-50, 50, 10))
    layout = [(x, z) for z in rows for x in range(-36, 44, 8)]
    bench.batch('scoreboard objectives add navcheck dummy', 'kill @e[type=!player]', 'forceload add -48 -64 47 79')
    bench.sprint(620)
    bench.batch('fill -44 189 -56 44 189 73 stone', 'fill -5 190 -4 5 192 28 air',
                *(f'fill {x} 190 {z} {x} 191 {z} stone' for x, z in layout))
    return rows, layout


def spawn_herd(bench, rows, layout, mode, managed=True, home_distance=22):
    bench.batch('kill @e[tag=herd]')
    bench.sprint(25)
    bench.batch('kill @e[type=item]', f'jepa performance navigation {mode}')
    bench.expected['navigation'] = mode
    bench.stats(0)
    for row, z in enumerate(rows):
        bench.batch(*(f'summon cow {x+.5} 190 {z-1.25+home_distance} '
                      f'{{UUID:[I;7602,{j},0,1],Tags:["herd","row{row}"],'
                      'PersistenceRequired:1b,OnGround:1b,Rotation:[0f,0f]}'
                      for j, (x, z0) in enumerate(layout) if z0 == z))
    if home_distance:
        bench.batch(f'execute as @e[tag=herd] at @s run tp @s ~ ~ ~-{home_distance} 0 0')
    if managed:
        bench.batch('execute as @e[tag=herd] run jepa needs 0 0')


def score_herd(bench, rows):
    bench.batch(*(f'tag @e[tag=row{row},x=-44,y=189,z={z+2},dx=88,dy=4,dz=7] add crossed'
                  for row, z in enumerate(rows)),
                'execute store result score passed navcheck if entity @e[tag=crossed]')
    passed = int(query(bench, 'scoreboard players get passed navcheck', 'passed has ').split()[0])
    query(bench, 'execute unless entity @e[tag=herd,nbt=!{Health:10.0f}] run say herd_healthy',
          'herd_healthy')
    return passed


def herd(bench, report):
    rows, layout = herd_arena(bench)
    report['herd'] = []
    for i, mode in enumerate(('off', 'on') + ('off', 'on', 'on', 'off') * 2):
        spawn_herd(bench, rows, layout, mode)
        before = bench.stats(len(layout))
        t0 = bench.game_time()
        mspt = bench.sprint(79)
        elapsed = bench.game_time() - t0
        after = bench.stats(len(layout))
        passed = score_herd(bench, rows)
        delta = {key: int(after[key]) - int(before[key]) for key in COUNTERS}
        result = dict(warmup=i < 2, navigation=mode, actors=len(layout), elapsed_ticks=elapsed,
                      mspt=mspt, crossed=passed, full_health=True, counter_delta=delta)
        report['herd'].append(result)
        print(result, flush=True)
        if elapsed != 80 or (mode == 'off' and delta['nav_steers']):
            raise RuntimeError('Invalid herd trial')

    measured = report['herd'][2:]
    off, on = ([r for r in measured if r['navigation'] == mode] for mode in ('off', 'on'))
    report['checks']['herd'] = dict(
        progress=min(r['crossed'] for r in on) > max(r['crossed'] for r in off),
        fewer_paths=max(r['counter_delta']['nav_paths'] for r in on)
                    < min(r['counter_delta']['nav_paths'] for r in off),
        steered=all(r['counter_delta']['nav_completed'] > 0 for r in on))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True, help='historical 0.7.6 JAR. For fixed targets run completion_test.py')
    parser.add_argument('--herd', action='store_true', help='also time paired 100-cow trials')
    args = parser.parse_args()
    if not args.jar.is_file():
        parser.error(f'Mod jar not found: {args.jar}')
    build = ROOT / 'build'
    build.mkdir(exist_ok=True)
    lab = Path(tempfile.mkdtemp(prefix='navigation-', dir=build))
    prepare(lab, args.jar)
    install_probe(lab, "NavigationProbe", "navigation_probe")
    props = lab / 'server.properties'
    settings = dict(line.split('=', 1) for line in props.read_text().splitlines())
    settings.update({'server-ip': '127.0.0.1', 'server-port': str(PORT), 'white-list': 'true'})
    props.write_text(''.join(f'{key}={value}\n' for key, value in settings.items()))
    report = dict(port=PORT, requested_ticks=TICKS, sample_ticks=SAMPLE_TICKS, uuid=UUID,
                  jar_sha256=hashlib.sha256((lab / 'mods/nano.jar').read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  trials=[], checks={})
    print(f'Navigation lab: {lab}', flush=True)
    command = [str(ROOT / 'tools/jdk/bin/java'), '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
    if (lab / 'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (lab / 'server.log').open('w', buffering=1) as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        bench = Bench(proc, log)
        watchdog = Timer(240, proc.kill)
        watchdog.start()
        try:
            arena(bench)
            report['probe'] = 'JEPA navigation probe passed' in (lab / 'server.log').read_text()
            if not report['probe']:
                raise RuntimeError('Missing navigation probe')
            for case in ('bypass', 'closed', 'near', 'changed'):
                off, on = (dict(case=case, navigation=mode) for mode in ('off', 'on'))
                for row in (off, on):
                    report['trials'].append(row)
                    run_trial(bench, row)
                report['checks'][case] = compare(off, on)
            if args.herd:
                herd(bench, report)
        except Exception as error:
            report['error'] = str(error)
            raise
        finally:
            (lab / 'navigation.json').write_text(json.dumps(report, indent=2) + '\n')
            try:
                if proc.poll() is None:
                    bench.send('stop')
                stdout, _ = proc.communicate(timeout=30)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                proc.kill()
                stdout, _ = proc.communicate()
            finally:
                watchdog.cancel()
            log.write(stdout)
    print(report['checks'], flush=True)
    return 0 if proc.returncode == 0 and all(all(checks.values()) for checks in report['checks'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
