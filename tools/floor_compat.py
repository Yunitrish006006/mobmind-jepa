"""Check floor auto-detection, sampling and lockout on disposable loopback servers."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from scale_test import Bench, ROOT, SEED, PORT, check_floor, prepare

BUILD = ROOT / 'build'
JDK = ROOT / 'tools/jdk/bin'
CASES = dict(base='on', benign='sample', conflict='off', fault='sample')


def fixture(lab, case):
    meta = dict(schemaVersion=1, id='floor_fixture', version='1.0.0', environment='server')
    with zipfile.ZipFile(lab / 'mods/floor-fixture.jar', 'w') as jar:
        if case in ('conflict', 'fault'):
            name = 'FloorConflictMixin' if case == 'conflict' else 'FloorSampleFault'
            classes = lab / 'classes'
            mixin = next((lab/'libraries/net/fabricmc/sponge-mixin').rglob('*.jar'))
            subprocess.run([JDK/'javac', '--release', '25', '-proc:none', '-cp', f'{BUILD}/cp/*:{mixin}:{lab}/mods/nano.jar',
                            '-d', classes, ROOT/f'tests/{name}.java'], check=True)
            meta['mixins'] = ['fixture.mixins.json']
            jar.writestr('fixture.mixins.json', json.dumps(dict(required=True, package='fixture.mixin',
                         compatibilityLevel='JAVA_21', mixins=[name], injectors=dict(defaultRequire=1))))
            for path in classes.rglob('*.class'):
                jar.write(path, str(path.relative_to(classes)))
        jar.writestr('fabric.mod.json', json.dumps(meta))


def counters(stats):
    return {k: v if not v.isdigit() else int(v) for k, v in stats.items() if k.startswith('floor')}


def exercise(b, expected, case):
    conflict = case == 'conflict'
    b.wait('Done (')
    b.batch('gamerule minecraft:spawn_mobs false', 'forceload add -32 -32 31 31')
    for _ in range(50):
        b.sprint(100)
        b.send('execute if loaded -20 190 -20 if loaded 20 190 20 if loaded -20 190 20 '
               'if loaded 20 190 -20 run say ready', 'say checked')
        ready = False
        for line in b.proc.stdout:
            b.log.write(line)
            if 'ready' in line:
                ready = True
            if 'checked' in line:
                break
        if ready:
            break
    else:
        raise RuntimeError('arena unavailable')
    b.batch('tick freeze', 'time set noon', 'jepa rebirth chance 0', 'kill @e[type=!player]',
            'fill -20 189 -20 20 189 20 stone', 'fill -21 189 -21 21 192 -21 glass',
            'fill -21 189 21 21 192 21 glass', 'fill -21 189 -20 -21 192 20 glass',
            'fill 21 189 -20 21 192 20 glass', 'jepa performance auto', 'jepa performance workers 1')
    for z in range(-14, 15, 4):
        b.batch(*(f'summon {"cow" if i%2 else "villager"} {x+.5} 190 {z+.5} {{PersistenceRequired:1b}}'
                  for i, x in enumerate(range(-14, 15, 4))))
    b.sprint(5)
    initial = b.stats(64)
    if initial['floor'] != expected or initial['floor_auto'] != expected:
        raise RuntimeError(counters(initial))
    b.sprint(130)
    after = b.stats(64)
    if 'floor_section_scans' in after:
        direct = int(after['floor_section_scans'])
        via_chunk = int(after['floor_chunk_scans'])
        if (direct > 0) != (expected == 'on') or (expected == 'sample' and not via_chunk):
            raise RuntimeError('unexpected section read path: ' + str(counters(after)))
    if case == 'fault':
        result = dict(auto=counters(initial), detected=counters(after))
        if not (after['floor'] == 'off' and int(after['floor_mismatch']) == 1
                and int(after['floor_checked']) == 1001 and 1000 < int(after['floor_hits']) <= 2000):
            raise RuntimeError(result)
        b.batch('jepa performance floor on', 'jepa performance floor verify', 'jepa performance floor auto')
        b.sprint(20)
        result['locked'] = counters(b.stats(64))
        if result['locked'] != result['detected']:
            raise RuntimeError(result)
        return result
    check_floor(initial, after)
    result = dict(auto=counters(after))
    if expected == 'sample' and int(after['floor_hits']) < 5000:
        raise RuntimeError('not enough sample windows')
    if conflict and 'FloorConflictMixin' not in after['floor_reason']:
        raise RuntimeError('missing conflict attribution')
    b.batch('jepa performance floor verify')
    before = b.stats(64)
    b.sprint(60)
    after = b.stats(64)
    result['verify'] = counters(after)
    if conflict:
        if after['floor'] != 'off' or int(after['floor_mismatch']) != 1 or after['floor_reason'] != 'mismatch':
            raise RuntimeError(result)
    else:
        if before['floor'] != 'verify':
            raise RuntimeError(result)
        check_floor(before, after)
    b.batch('jepa performance floor off', 'jepa performance floor on',
            'jepa performance floor verify', 'jepa performance floor auto')
    b.sprint(10)
    final = b.stats(64)
    result['restored'] = counters(final)
    if final['floor'] != expected or (conflict and counters(final) != counters(after)):
        raise RuntimeError(result)
    return result


def run(case, extra, expected, *, module=BUILD/'nano.jar', logs=BUILD):
    with tempfile.TemporaryDirectory(prefix='compat-', dir=BUILD) as tmp:
        lab = Path(tmp)
        prepare(lab, module)
        props = lab/'server.properties'
        props.write_text(props.read_text().replace(f'server-port={PORT}', f'server-port={25578+list(CASES).index(case) if case in CASES else 25582}'))
        if case in ('benign', 'conflict', 'fault'):
            fixture(lab, case)
        for i, jar in enumerate(extra):
            shutil.copyfile(jar, lab/f'mods/extra-{i}.jar')
        args = [JDK/'java', '-Xmx2G', '-XX:TieredStopAtLevel=1', '-XX:ActiveProcessorCount=2', '-Djepa.floor=auto',
                '-jar', 'fabric-server-launch.jar', 'nogui']
        with (logs/f'floor-{case}.log').open('w', buffering=1) as log, subprocess.Popen(
                args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True) as proc:
            b = Bench(proc, log)
            try:
                result = exercise(b, expected, case)
            finally:
                if proc.poll() is None:
                    b.send('stop')
                    for line in proc.stdout:
                        log.write(line)
            if proc.wait():
                raise RuntimeError(f'server failed, see {log.name}')
        if extra:
            result['extra'] = [jar.name for jar in extra]
        result.update(case=case, actors=64, seed=SEED, jars={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((lab/'mods').glob('*.jar'))})
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--extra', type=Path, action='append', default=[])
    group.add_argument('--case', choices=CASES, action='append')
    parser.add_argument('--expect', choices=['off', 'sample'], default='sample')
    parser.add_argument('--output', type=Path, default=BUILD/'floor-compat.json')
    parser.add_argument('--jar', type=Path, default=BUILD/'nano.jar')
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    cases = [('custom', args.expect)] if args.extra else [(key, CASES[key]) for key in args.case or CASES]
    report = []
    for case, expected in cases:
        result = run(case, args.extra, expected, module=args.jar, logs=args.output.parent)
        report.append(result)
        print(case, result['auto'], result.get('verify', result.get('detected')), flush=True)
    args.output.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
