"""Loopback Fabric checks for native calves, grazing and autonomous wild wolf pups.

Requires the configured server and accepted EULA used by scale_test.py.
python3 -B tools/ecology_species.py --jar build/nano.jar --output build/v1/matrix/species.json
"""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from threading import Timer
from uuid import UUID
import zipfile

if __package__:
    from .ecology_population import LAB, Matrix, digest, fields, require, scale
else:
    from ecology_population import LAB, Matrix, digest, fields, require, scale


SEED = 10104
GRAZERS = {'villager': (-16, 'hay_block'), 'slime': (16, 'moss_block'),
           'bat': (32, 'oak_leaves[persistent=true]')}


def summon(kind, x, z=0, extra=''):
    return (f'summon {kind} {x+.5} 190 {z+.5} '
            f'{{{extra}OnGround:1b,PersistenceRequired:1b}}')


def inspect(bench, kind):
    rows = [fields(r) for r in bench.query(f'execute as @e[type={kind}] run jepa inspect')
            if r.startswith('id=')]
    keys = ('lineage', 'life', 'traits', 'parent_a', 'parent_b', 'age_ticks', 'nutrition',
            'ready_at', 'hunger', 'consumed', 'bites', 'hits', 'tamed', 'goal', 'driver')
    return [{k: row[k] for k in keys if k in row} for row in rows]


def counters(bench, births, living):
    total, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    require(int(total['native_births']) == 1 and int(total['births']) == births and int(total['living']) == living
            and total['reborn'] == total['deaths'] == '0', total)
    return total


def family(founders, after):
    """Independently replay Mind.offspring with the child's UUID.hashCode()."""
    parents = {a['lineage']: a for a in founders}
    require(len(parents) == 2 and len(after) == 3, after)
    child, = [a for a in after if a['lineage'] not in parents]
    adults = [a for a in after if a['lineage'] in parents]
    require({a['lineage'] for a in adults} == set(parents)
            and {child['parent_a'], child['parent_b']} == set(parents)
            and int(child['age_ticks']) < 0 and child['life'] == '1', after)
    a, b, c, d = struct.unpack('>4I', UUID(child['lineage']).bytes)
    seed = a ^ b ^ c ^ d
    expected = 0
    for shift in (0, 8, 16):
        low, high = sorted((int(p['traits'], 16) >> shift) & 255 for p in founders)
        weight = .25 + ((seed >> shift) & 255)/510
        expected |= int(low + (high-low)*weight + .5) << shift
    require(int(child['traits'], 16) == expected, (child, expected))
    return dict(parents=adults, child=child, expected_traits=f'{expected:06x}')


def plants(bench):
    for kind, (x, food) in GRAZERS.items():
        bench.query(f'fill {x-2} 189 -2 {x+2} 194 2 stone hollow',
                    f'fill {x-1} 189 -1 {x+1} 189 1 {food}',
                    summon(kind, x, extra='Size:0,' if kind == 'slime' else ''),
                    f'execute as @e[type={kind}] run jepa needs 95 5')
        if kind == 'bat':
            bench.query(f'setblock {x} 190 1 {food}')
    bench.sprint(45)
    result = {}
    for kind, (x, food) in GRAZERS.items():
        actor, = inspect(bench, kind)
        layers = [189, 190] if kind == 'bat' else [189]
        stocks = [fields(r) for y in layers
                  for r in bench.query(f'execute positioned {x} {y} 0 run jepa ecology stock {kind} 1')
                  if r.startswith('stock='+kind+' ')]
        debt = sum(int(r['capacity'])-int(r['remaining']) for r in stocks)
        used = int(actor['consumed'])
        require(len(stocks) == len(layers) and 0 < debt <= used and float(actor['hunger']) < 95
                and int(actor['nutrition']) == used, (kind, actor, stocks))
        result[kind] = dict(food=food, actor=actor, stock=stocks)
    return result


def native_calf(bench):
    bench.query('fill -34 189 -2 -30 194 2 stone hollow',
                summon('cow', -33, extra='InLove:500,Age:0,'),
                summon('cow', -31, extra='InLove:500,Age:0,'))
    bench.sprint(10)
    founders = inspect(bench, 'cow')
    require(any(a['goal'] == 'breed' and a['driver'] == 'native' for a in founders), founders)
    bench.sprint(100)
    result = family(founders, inspect(bench, 'cow'))
    result.update(before=founders, counters=counters(bench, births=0, living=6))
    return result


def wolf_pup(bench):
    # Two independent hunts behind a solid partition. Sheep are unmanaged.
    bench.query('fill -2 189 -2 2 194 2 stone hollow', 'fill 0 190 -1 0 193 1 stone')
    for x in (-1, 1):
        bench.query(summon('sheep', x, -1, 'NoAI:1b,'), summon('sheep', x, 1, 'NoAI:1b,'),
                    summon('wolf', x, extra='Age:0,'))
    bench.query('execute as @e[type=wolf] run jepa needs 75 0')
    before = inspect(bench, 'wolf')
    require(len(before) == 2 and all(a['tamed'] == 'false' and float(a['hunger']) == 75
            and int(a['nutrition']) == int(a['bites']) == 0 for a in before), before)
    start = bench.game_time()
    for _ in range(40):
        bench.sprint(20)
        if any(r.startswith('ecology=on ') for r in bench.query('execute unless entity @e[type=sheep] run jepa ecology')):
            break
    else:
        raise ValueError(('unfinished hunt', inspect(bench, 'wolf')))
    fed = inspect(bench, 'wolf')
    require({a['lineage'] for a in fed} == {a['lineage'] for a in before}
            and all(int(a['hits']) >= int(a['bites']) >= 2 and int(a['nutrition']) >= 6000
                    and float(a['hunger']) < 45 for a in fed), fed)
    counters(bench, births=0, living=8)
    joined = bench.game_time()
    # Only open the partition. Both wolves still have to approach and stay safe.
    bench.query('fill 0 190 -1 0 193 1 air')
    for _ in range(20):
        bench.sprint(40)
        after = inspect(bench, 'wolf')
        if len(after) >= 3:
            break
    result = family(fed, after)
    reserves = {a['lineage']: int(a['nutrition']) for a in fed}
    require(all(a['tamed'] == 'false' and int(a['ready_at']) > joined
                and int(a['nutrition']) == reserves[a['lineage']]-6000 for a in result['parents']), result)
    result.update(before=before, fed=fed, hunt_ticks=joined-start, pairing_ticks=bench.game_time()-joined,
                  counters=counters(bench, births=1, living=9))
    return result


def hunt_and_forage(bench):
    # Close walls isolate the prey from other villagers. Only successful
    # strikes can supply the zombie with nutrition.
    bench.query('fill 22 189 -1 25 194 1 stone hollow',
                summon('villager', 23, extra='NoAI:1b,'), summon('zombie', 24),
                'execute as @e[type=zombie] run jepa needs 90 0')
    for _ in range(20):
        bench.sprint(10)
        zombie, = inspect(bench, 'zombie')
        if int(zombie['bites']) > 0:
            break
    require(0 < int(zombie['bites']) <= int(zombie['hits']) and float(zombie['hunger']) < 90
            and int(zombie['consumed']) == int(zombie['nutrition']) == int(zombie['bites'])*3000, zombie)
    # Start off the grass. Same hunger, age and orientation on both sides.
    # The wall must prevent feeding on an unseen resource.
    for x in (6, 10):
        bench.query(f'fill {x-1} 189 -1 {x+1} 194 7 stone hollow',
                    f'fill {x} 189 2 {x} 189 6 grass_block',
                    summon('cow', x, extra='Tags:["walk"],Rotation:[0f,0f],Age:0,' if x==6
                           else 'Tags:["wall"],Rotation:[0f,0f],Age:0,'))
    bench.query('fill 10 190 1 10 193 1 stone',
                'execute as @e[tag=walk] run jepa needs 95 0',
                'execute as @e[tag=wall] run jepa needs 95 0')
    def read(tag):
        row, = [fields(r) for r in bench.query(f'execute as @e[tag={tag}] run jepa inspect')
                if r.startswith('id=')]
        return {k: row[k] for k in ('goal','hunger','nutrition','consumed','eat_ticks')}
    bench.sprint(4)
    start = read('walk')
    require(start['goal'] == 'forage' and int(start['nutrition']) == 0, start)
    bench.sprint(80)
    meal, blocked = read('walk'), read('wall')
    require(int(meal['nutrition']) == int(meal['consumed']) >= 6000 and int(meal['eat_ticks']) > 0, meal)
    require(int(blocked['nutrition']) == int(blocked['consumed']) == int(blocked['eat_ticks']) == 0, blocked)
    return dict(zombie=zombie, approach=start, meal=meal, blocked=blocked)


def observe(bench, report):
    bench.wait('Done (')
    bench.query('tick freeze', 'gamerule minecraft:spawn_mobs false', 'gamerule minecraft:random_tick_speed 0',
                'forceload add -48 -16 47 15', 'time set midnight')
    bench.sprint(850)
    bench.batch('kill @e[type=!player]')
    bench.sprint(25)
    bench.query('jepa mode full')
    bench.expected.update(profile='FULL', workers='0', social='off')
    bench.stats(0)
    report['grazers'] = plants(bench)
    report['native_cow'] = native_calf(bench)
    report['wild_wolf'] = wolf_pup(bench)
    bench.stats(9)
    report["access"] = hunt_and_forage(bench)


def launch(lab, jar, report):
    scale.prepare(lab, jar)
    report.update(jar_sha256=digest(lab/'mods/nano.jar'), model_sha256=digest(lab/'jepa/active.bin'),
                  server_sha256=digest(lab/'server.jar'))
    settings = lab/'jepa/settings.json'
    config = json.loads(settings.read_text())
    config.update(mode='TEST', chance=0, profile='FULL', workers=0, memory='OFF')
    settings.write_text(json.dumps(config))
    props = lab/'server.properties'
    values = dict(line.split('=', 1) for line in props.read_text().splitlines())
    values.update({'level-seed': SEED, 'server-ip': '127.0.0.1', 'server-port': 25598,
                   'white-list': 'true', 'difficulty': 'normal'})
    props.write_text(''.join(f'{k}={v}\n' for k, v in values.items()))
    args = [scale.ROOT/'tools/jdk/bin/java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2',
            '-XX:TieredStopAtLevel=1', '-Djava.io.tmpdir='+str(lab), '-Djepa.ecology=on', '-Djepa.social=off']
    if (lab/'mods/workspace_proxy.jar').is_file():
        args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    args.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (LAB/'species.log').open('w', buffering=1) as log, subprocess.Popen(
            args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=dict(os.environ, TMPDIR=str(lab))) as proc:
        timer = Timer(360, proc.kill)
        timer.start()
        try:
            observe(Matrix(proc, log), report)
        finally:
            try:
                out, _ = proc.communicate('stop\n', timeout=40)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
            finally:
                timer.cancel()
            log.write(out)
        require(proc.returncode == 0, log.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=LAB/'species.json')
    args = parser.parse_args()
    LAB.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.jar) as archive:
        version = json.loads(archive.read('fabric.mod.json'))['version']
    report = dict(version=version, seed=SEED, driver_sha256=digest(Path(__file__)), passed=False)
    try:
        with tempfile.TemporaryDirectory(dir=LAB, prefix='species-') as local:
            launch(Path(local), args.jar, report)
        report['passed'] = True
    finally:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
    print('PASS', args.output)


if __name__ == '__main__':
    main()
