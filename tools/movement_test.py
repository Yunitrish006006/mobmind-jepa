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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=BUILD/'nano.jar')
    parser.add_argument('--output', type=Path, default=BUILD/'movement.json')
    parser.add_argument('--extra', type=Path, action='append', default=[])
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='movement-', dir=BUILD) as tmp:
        lab = Path(tmp)
        prepare(lab, options.jar)
        props = lab/'server.properties'
        props.write_text(props.read_text().replace(f'server-port={PORT}', 'server-port=25587'))
        for i, jar in enumerate(options.extra):
            shutil.copyfile(jar, lab/f'mods/extra-{i}.jar')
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
                for _ in range(50):
                    b.sprint(100)
                    b.send('execute if loaded -20 190 -20 if loaded 20 190 20 if loaded -20 190 20 '
                           'if loaded 20 190 -20 run say ready', 'say checked')
                    ready = False
                    for line in proc.stdout:
                        log.write(line)
                        if 'ready' in line:
                            ready = True
                        if 'checked' in line:
                            break
                    if ready:
                        break
                else:
                    raise RuntimeError('arena unavailable')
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
