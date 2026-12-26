"""Verify the composed movement guards on disposable Fabric worlds."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from floor_compat import BUILD, JDK, PORT, SEED, Bench, prepare
from perception_test import install_probe
from scale_test import check_spatial
import search_probe


def check(result):
    support = int(result['support_checked'])
    contact = int(result['contact_checked'])
    if result['floor'] != 'verify' or int(result['floor_mismatch']):
        raise RuntimeError('unexpected floor mode or collision mismatch')
    for name, value in [('support', support), ('contact', contact)]:
        if value < 100 or value != int(result[f'{name}_hits']):
            raise RuntimeError(f'incomplete {name} checks')
    check_spatial(result, 'verify')
    counts = [int(result[f'spatial_{kind}']) for kind in ('vision', 'collision', 'push')]
    if min(counts) <= 0 or sum(counts) != int(result['spatial_queries']):
        raise RuntimeError('missing nearby or perception queries')
    if int(result['path_column_checks']) == 0 or int(result['path_column_hits']) == 0:
        raise RuntimeError('no verified neighbour scans')


def wait_for_arena(bench, edge):
    corners = ' '.join(f'if loaded {x} 190 {z}' for x in (-edge, edge) for z in (-edge, edge))
    for _ in range(50):
        bench.sprint(100)
        bench.send(f'execute {corners} run say movement_ready', 'say movement_checked')
        ready = False
        for line in bench.proc.stdout:
            bench.log.write(line)
            if 'movement_ready' in line:
                ready = True
            if 'movement_checked' in line:
                break
        if ready:
            return
    raise RuntimeError('arena unavailable')


def measure_geometry(bench, lab):
    # The outermost sweep crosses x/z = +/-32. Let deaths finish and wait
    # for the additional chunks before rebuilding the floor and clearing walls.
    bench.batch('kill @e[type=!player]', 'forceload add -48 -48 47 47')
    wait_for_arena(bench, 36)
    bench.batch('kill @e[type=!player]', 'fill -36 189 -36 36 189 36 stone',
                'fill -36 190 -36 36 194 36 air',
                'summon cow 0.5 190 0.5 {OnGround:1b,Tags:["floor_probe"]}')
    bench.stats(1)
    start = bench.game_time()
    bench.send('measure_floor', 'say movement_geometry_done')
    crossings = []
    for line in bench.proc.stdout:
        bench.log.write(line)
        if 'JEPA floor_cross_section=' in line:
            crossings.append(int(line.split('JEPA floor_cross_section=')[1]))
        if 'movement_geometry_done' in line:
            break
    elapsed = bench.game_time() - start
    path = lab / 'floor-count'
    count = int(path.read_text()) if path.is_file() else None
    if elapsed or crossings != [3] or count != 5145:
        raise RuntimeError(f'floor geometry failed: count={count}, crossings={crossings}, elapsed={elapsed}')
    return dict(geometry=count, geometry_cross_section=crossings[0],
                geometry_elapsed_ticks=elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=BUILD/'nano.jar')
    parser.add_argument('--output', type=Path, default=BUILD/'movement.json')
    parser.add_argument('--extra', type=Path, action='append', default=[])
    parser.add_argument('--geometry', action='store_true',
                        help='Compare floor geometry against vanilla after both movement scenes')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='movement-', dir=BUILD) as tmp:
        lab = Path(tmp)
        prepare(lab, options.jar)
        props = lab/'server.properties'
        props.write_text(props.read_text().replace(f'server-port={PORT}', 'server-port=25587'))
        for i, jar in enumerate(options.extra):
            shutil.copyfile(jar, lab/f'mods/extra-{i}.jar')
        if options.geometry:
            # Both compilers share probe-classes. Package the search probe
            # first because it collects all classes in that directory.
            search_probe.install(lab)
        install_probe(lab, 'SpatialNearbyProbe', 'spatial_nearby_probe')
        cmd = [JDK/'java', '-Xmx2G', '-XX:ActiveProcessorCount=2', '-XX:TieredStopAtLevel=1',
               '-Djepa.spatialCache=verify', '-Djepa.search=on', '-Djepa.verifySearch=true',
               '-Djepa.floor=verify', '-jar', 'fabric-server-launch.jar', 'nogui']
        logpath = options.output.with_suffix('.log')
        with logpath.open('w', buffering=1) as log, subprocess.Popen(
                cmd, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
            b = Bench(proc, log)
            try:
                b.wait('Done (')
                b.batch('time query gametime')
                if 'JEPA spatial nearby probe passed' not in logpath.read_text():
                    raise RuntimeError('detached candidate probe did not run')
                b.batch('gamerule minecraft:spawn_mobs false', 'forceload add -32 -32 31 31')
                wait_for_arena(b, 20)
                b.batch('tick freeze', 'time set noon', 'jepa rebirth chance 0', 'kill @e[type=!player]',
                        'fill -20 189 -20 20 189 20 stone', 'fill -21 189 -21 21 192 21 glass outline',
                        'fill -20 189 -20 20 189 20 stone', 'fill -20 190 -20 20 193 20 air',
                        'jepa performance auto', 'jepa performance workers 1')
                report = dict(seed=SEED, actors=64, detached=True, scenes={},
                              jar_sha256=hashlib.sha256((lab/'mods/nano.jar').read_bytes()).hexdigest(),
                              extra={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in options.extra})
                previous = {}
                for scene, spacing in [('sparse', 4), ('dense', 1)]:
                    b.batch('kill @e[type=!player]')
                    b.sprint(22)
                    for row in range(8):
                        b.batch(*(f'summon {"cow" if i%2 else "villager"} {(i-3.5)*spacing+.5} 190 {(row-3.5)*spacing+.5} '
                                  f'{{PersistenceRequired:1b,UUID:[I;{SEED},15,{row},{i}]}}' for i in range(8)))
                    b.sprint(120)
                    stats = b.stats(64)
                    check(stats)
                    report['scenes'][scene] = {k:v for k,v in stats.items() if k.startswith((
                        'floor','contact','support','spatial','section','path_','nav_','predictions','failures'))}
                    delta = {key: int(stats[key]) - int(previous.get(key, 0))
                             for key in ('spatial_queries','spatial_vision','spatial_push','spatial_collision',
                                         'path_column_checks','path_column_hits','support_checked','contact_checked')}
                    if min(delta.values()) <= 0:
                        raise RuntimeError(f'inactive scene {scene}: {delta}')
                    report['scenes'][scene]['delta'] = delta
                    previous = stats
                    print(scene,delta,flush=True)
                if options.geometry:
                    report.update(measure_geometry(b, lab))
                    print('geometry', report['geometry'], 'cross-section', report['geometry_cross_section'], flush=True)
            finally:
                if proc.poll() is None:
                    b.send('stop')
                    for line in proc.stdout:
                        log.write(line)
            if proc.wait():
                raise RuntimeError('server failed')
        options.output.write_text(json.dumps(report,indent=2)+'\n')


if __name__ == '__main__':
    main()
