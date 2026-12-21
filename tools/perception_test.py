"""Check the cow's first decision around a stationary wolf on a local server.

Run with python3 tools/perception_test.py after building build/nano.jar.
Run with --jar build/v071.jar --baseline to verify the old blind spot.
Use --jar build/v072.jar --center-only to check partial occlusion in 0.7.2.
Requires the configured Fabric server, local Java, and an accepted EULA.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Timer
import zipfile

from scale_test import Bench, ROOT, prepare as prepare_server

COW = '@e[type=cow,tag=perception_cow,limit=1]'
WOLF = '@e[type=wolf,tag=perception_wolf,limit=1]'
OWNER = '[I;7242,1,0,1]'
PORT = 25577
SEED = 7242
ORIGIN = (0.5, 190, 0.5)
# Facing +Z. The diagonal has a 3-block horizontal range at 30 degrees.
CASES = {
    'front': (0.5, 190, 3.5),
    'diagonal': (-1.0, 190, 3.098076),
    'wall': (0.5, 190, 3.5),
    'body': (0.5, 190, 3.5),
    'behind': (0.5, 190, -2.5),
    'invisible': (0.5, 190, 3.5),
    'tame': (0.5, 190, 3.5),
    'distant': (0.5, 190, 5.5),
    'large_body': (0.5, 190, -2.5),
}
PARTIAL = ('left_gap', 'right_gap', 'low_wall')
SHIELDS = {
    'body': (0.5,), 'left_gap': (0.92,), 'right_gap': (0.08,),
    'pair': (0.92, 0.08), 'dense': (0.5,), 'hidden_shield': (0.5,),
}
EXTRA = (*PARTIAL, 'pair', 'dense', 'hidden_shield', 'negative_body')
CASES.update(dict.fromkeys(EXTRA, CASES['front']))
CASES['negative_body'] = CASES['behind']


def prepare(lab, jar, port):
    prepare_server(lab, jar)
    props = lab / 'server.properties'
    settings = dict(line.split('=', 1) for line in props.read_text().splitlines() if '=' in line)
    settings.update({'server-port': port, 'level-seed': SEED, 'white-list': 'true', 'difficulty': 'normal'})
    props.write_text(''.join(f'{k}={v}\n' for k, v in settings.items()))


def inspect(bench):
    bench.send(f'execute as {COW} run jepa inspect')
    return dict(re.findall(r'(\w+)=([\w.\-]+)', bench.wait('[JEPA] id=')))


def require(bench, condition, marker):
    bench.send(f'execute {condition} run say {marker}', 'say perception_checked')
    for line in bench.proc.stdout:
        bench.log.write(line)
        if marker in line:
            bench.wait('perception_checked')
            return True
        if 'perception_checked' in line:
            break
    raise RuntimeError(f'Fixture verification failed: {condition}')


def at_position(selector, position):
    x, y, z = position
    return selector[:-1] + f',x={x},y={y},z={z},distance=..0.01]'


def arena(bench):
    bench.batch('tick freeze', 'gamerule minecraft:spawn_mobs false',
                'forceload add -32 -32 31 31', 'jepa mode full',
                'jepa memory off', 'jepa rebirth chance 0',
                'jepa performance workers 0', 'time set noon')
    bench.sprint(620)
    bench.batch('fill -12 189 -12 12 189 12 stone')


def trial(bench, row, report, number):
    baseline, center_only = report['baseline'], report['center_only']
    case, profile = row['case'], row['profile']
    x, y, z = CASES[case]
    origin = {'large_body': (2.0, 190, 0.5), 'negative_body': (-2.0, 190, 0.5)}.get(case, ORIGIN)
    bench.batch(f'kill {COW}', f'kill {WOLF}', 'kill @e[tag=shield]')
    bench.sprint(25)
    bench.batch('kill @e[type=item]', 'fill -2 190 2 2 192 2 air',
                f'jepa performance {profile}')
    if case == 'wall':
        bench.batch('fill -2 190 2 2 192 2 stone')
        require(bench, 'if block 0 191 2 stone', 'perception_wall_present')
    if case == 'low_wall':
        bench.batch('setblock 0 190 2 snow[layers=6]')
        require(bench, 'if block 0 190 2 snow[layers=6]', 'perception_low_wall')
    owner = f',Owner:{OWNER}' if case == 'tame' else ''
    bench.batch(f'summon wolf {x} {y} {z} '
                f'{{Tags:["perception_wolf"],NoAI:1b,PersistenceRequired:1b{owner}}}',
                f'summon cow {origin[0]} 190 0.5 {{Tags:["perception_cow"],'
                f'PersistenceRequired:1b,OnGround:1b,Rotation:[0f,0f],UUID:[I;{SEED},{number},0,0]}}')
    if case in ('large_body', 'negative_body'):
        # Just outside the positive or negative section boundary. At exactly
        # -16 the sheep would still be in the cow's own section.
        sx = 16.0 if case == 'large_body' else -16.05
        bench.batch(f'summon sheep {sx} 190 5.5 {{Tags:["shield"],NoAI:1b,PersistenceRequired:1b}}',
                    'attribute @e[tag=shield,limit=1] minecraft:scale base set 16')
        require(bench, f'if entity @e[tag=shield,x={sx},y=190,z=5.5,distance=..0.01]', 'perception_large_present')
    shields = [(sx, 190, 2.0) for sx in SHIELDS.get(case, ())]
    if case == 'dense':
        # Explicit decimals prevent /summon from centering integer X/Z on a block.
        shields.extend((float(sx), 190, float(sz)) for sx in (-1, 0, 1, 2) for sz in (8, 9, 10, 11))
    if shields:
        bench.batch(*(f'summon sheep {sx} {sy} {sz} {{Tags:["shield"],NoAI:1b,PersistenceRequired:1b}}'
                      for sx, sy, sz in shields))
        for pos in shields:
            require(bench, 'if entity ' + at_position('@e[type=sheep,tag=shield]', pos), 'perception_shield_present')
        if case == 'hidden_shield':
            bench.batch('effect give @e[tag=shield] minecraft:invisibility 30 0 true')
            require(bench, 'if entity @e[tag=shield,nbt={active_effects:[{id:"minecraft:invisibility"}]}]',
                    'perception_shield_hidden')
    if case == 'invisible':
        bench.batch(f'effect give {WOLF} minecraft:invisibility 30 0 true')
    effect = ',active_effects:[{id:"minecraft:invisibility"}]' if case == 'invisible' else ''
    wolf = at_position(WOLF, (x, y, z))[:-1] + f',nbt={{NoAI:1b{owner}{effect}}}]'
    row['wolf_before'] = require(bench, f'if entity {wolf}', 'perception_wolf_before')

    row['initial'] = inspect(bench)
    if row['initial']['decisions'] != '0' or row['initial']['memory_mode'] != 'off':
        raise RuntimeError(f'Unexpected initial cow state: {row["initial"]}')

    del row['initial']
    cow = at_position(COW, origin)[:-1] + ',nbt={Rotation:[0f,0f]}]'
    for tick in range(1, 41):
        require(bench, f'if entity {cow}', 'perception_cow_ready')
        # A single simulation tick keeps the first scan's seen/goal fields
        # observable even if that decision immediately turns the cow away.
        bench.sprint(1)
        state = inspect(bench)
        if state['decisions'] != '0':
            break
    else:
        raise RuntimeError('Cow made no decision within 40 ticks')

    fields = ('goal', 'seen', 'focused', 'damage', 'decisions', 'rays_now', 'memory_mode', 'lineage')
    if not (baseline or center_only):
        fields += ('focus_rays', 'pruned')
    row.update(tick=tick, first_decision={k: state.get(k) for k in fields})
    row['wolf_after'] = require(bench, f'if entity {wolf}', 'perception_wolf_after')
    flee = not baseline and (case in ('front', 'diagonal', 'hidden_shield')
                             or (not center_only and case in PARTIAL))
    sheep = case in ('body', 'large_body', 'negative_body', 'pair', 'dense') or (center_only and case in ('left_gap', 'right_gap'))
    if not (baseline or center_only):
        expected_focus = {'front': 1, 'diagonal': 1, 'hidden_shield': 1, 'left_gap': 2,
                          'right_gap': 3, 'low_wall': 4, 'body': 4, 'wall': 4, 'pair': 4, 'dense': 4}
        if int(state['focus_rays']) != expected_focus.get(case, 0):
            return False
        if not report['depth_bands'] and int(state['pruned']) != 0:
            return False
        if report['depth_bands'] and case == 'dense' and int(state['pruned']) < 16:
            return False
    expected_rays = '5' if profile == 'eco' else '9'
    row['expected'] = dict(seen='sheep' if sheep else None if case == 'tame' else 'wolf' if flee else 'none',
                           flee=flee, rays_now=int(expected_rays))
    return (state['decisions'] == '1' and state['rays_now'] == expected_rays
            and state['memory_mode'] == 'off' and (state['goal'] == 'flee') == flee
            and (baseline or state.get('focused') == str(flee).lower())
            and state['damage'] == '0' and (case == 'tame' or state['seen'] == row['expected']['seen']))


def install_spatial_probe(lab):
    classes = lab / 'probe-classes'
    cp = f"{lab}/mods/nano.jar:{ROOT}/build/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*"
    subprocess.run([ROOT / 'tools/jdk/bin/javac', '--release', '25', '-proc:none', '-cp', cp,
                    '-d', classes, ROOT / 'tests/SpatialProbe.java'], check=True)
    with zipfile.ZipFile(lab / 'mods/spatial-probe.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(
            schemaVersion=1, id='spatial_probe', version='1.0.0', environment='server',
            entrypoints={'server': ['nano.SpatialProbe']})))
        jar.write(classes / 'nano/SpatialProbe.class', 'nano/SpatialProbe.class')


def run(lab, report):
    command = [str(ROOT / 'tools/jdk/bin/java'), '-Xms1G', '-Xmx3G',
               '-XX:ActiveProcessorCount=2', '-jar', 'fabric-server-launch.jar', 'nogui']
    if report['depth_bands']:
        command.insert(1, '-Djepa.depthBands=true')
    if report['spatial']:
        command.insert(1, '-Djepa.spatialCache=' + report['spatial'])
        install_spatial_probe(lab)
    path = lab / 'perception.json'
    with (lab / 'server.log').open('w', buffering=1) as logfile:
        proc = subprocess.Popen(command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        bench = Bench(proc, logfile)
        watchdog = Timer(240, proc.kill)
        watchdog.start()
        try:
            bench.wait('Done (')
            arena(bench)
            # Append new trials after both profiles to keep the original cow UUIDs.
            cases = [(name, profile) for profile in ('full', 'eco') for name in CASES if name not in EXTRA]
            if not report['baseline']:
                cases.extend((name, profile) for profile in ('full', 'eco') for name in EXTRA
                             if name != 'negative_body')
                if report['spatial']:
                    cases.extend(('negative_body', profile) for profile in ('full', 'eco'))
            for number, (case, profile) in enumerate(cases, 1):
                row = dict(case=case, profile=profile, wolf_position=CASES[case], passed=False)
                report['trials'].append(row)
                row['passed'] = trial(bench, row, report, number)
                state = row['first_decision']
                print(case, profile, state['seen'], state['goal'], 'PASS' if row['passed'] else 'FAIL',
                      flush=True)
            if report['spatial']:
                bench.send('jepa stats')
                stats = dict(re.findall(r'(\w+)=(\S+)', bench.wait('[JEPA] stats ')))
                report['cache'] = {k: v for k, v in stats.items() if k.startswith(('spatial', 'section_'))}
                logfile.flush()
                report['probe'] = 'JEPA spatial probe passed' in (lab / 'server.log').read_text()
                if not report['probe'] or stats['spatial'] != report['spatial']:
                    raise RuntimeError('Missing spatial probe or incorrect cache mode')
                if report['spatial'] != 'off':
                    if int(stats['spatial_queries']) < len(cases) or int(stats['spatial_mismatch']) or int(stats['spatial_fallback']):
                        raise RuntimeError('Missing spatial checks, candidate mismatch or fallback')
                    if report['spatial'] == 'verify' and stats['spatial_queries'] != stats['spatial_checked']:
                        raise RuntimeError('Incomplete verification')
        except Exception as error:
            report['error'] = str(error)
            raise
        finally:
            path.write_text(json.dumps(report, indent=2) + '\n')
            if proc.poll() is None:
                try:
                    bench.send('stop')
                    stdout, _ = proc.communicate(timeout=90)
                    logfile.write(stdout)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    stdout, _ = proc.communicate()
                    logfile.write(stdout)
                except BrokenPipeError:
                    proc.wait(timeout=90)
            watchdog.cancel()
            proc.stdin.close()
            proc.stdout.close()
            print(path, flush=True)
    return proc.returncode == 0 and all(row['passed'] for row in report['trials'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=ROOT / 'build/nano.jar')
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument('--spatial', choices=('off', 'verify', 'on'))
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument('--depth-bands', action='store_true', help='enable experimental distance bands')
    versions.add_argument('--center-only', action='store_true', help='expect 0.7.2 center ray only')
    versions.add_argument('--baseline', action='store_true', help='expect the 0.7.1 blind spot')
    args = parser.parse_args()
    if not args.jar.is_file():
        parser.error(f'Mod jar not found: {args.jar}')
    build = ROOT / 'build'
    build.mkdir(exist_ok=True)
    lab = Path(tempfile.mkdtemp(prefix='perception-', dir=build))
    prepare(lab, args.jar, args.port)
    report = dict(spatial=args.spatial, baseline=args.baseline, center_only=args.center_only, depth_bands=args.depth_bands,
                  seed=SEED, port=args.port, memory_mode='off',
                  jar_sha256=hashlib.sha256((lab / 'mods/nano.jar').read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  trials=[])
    print(f'Perception lab: {lab}', flush=True)
    return 0 if run(lab, report) else 1


if __name__ == '__main__':
    raise SystemExit(main())
