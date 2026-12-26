"""One isolated all-cow scale run, legacy live window and timed steady window.

python3 -B tools/steady_test.py --jar build/nano.jar --label r1 --output build/steady-probe/r1.json
A configured 26.4 server and accepted EULA are required. Run sequentially.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from scale_test import (Bench, BLOCK, COUNTS, ROOT, SEED, SOCIAL_SCENE, WARMUP,
                        check_floor, prepare, scheduler_cost)

BUILD = ROOT / 'build/steady-probe'
JDK = ROOT / 'tools/jdk/bin'
SOURCES = sorted((ROOT / 'tests/steady').glob('*.java'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(lab):
    """Append a server entrypoint, timing mixin and test classes to the disposable copy.

    A separate mod ID would change the production compatibility decisions.
    Preserve every original class, mixin and asset byte for byte.
    """
    target = lab / 'mods/nano.jar'
    original = lab / 'original.jar'
    target.rename(original)
    classes = lab / 'probe-classes'
    mixin = next((lab/'libraries/net/fabricmc/sponge-mixin').rglob('*.jar'))
    cp = f'{mixin}:{original}:{ROOT}/build/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*'
    subprocess.run([JDK / 'javac', f'-J-Djava.io.tmpdir={lab}', '--release', '25',
                    '-proc:none', '-cp', cp, '-d', classes, *SOURCES], check=True)
    probe = lab / 'probe.jar'
    with zipfile.ZipFile(probe, 'w') as bundle:
        bundle.writestr(zipfile.ZipInfo('steady.mixins.json'), json.dumps(dict(
            required=True, package='steady.mixin', compatibilityLevel='JAVA_21',
            mixins=['SteadyStart'], injectors=dict(defaultRequire=1))))
        for path in sorted(classes.rglob('*.class')):
            bundle.writestr(zipfile.ZipInfo(path.relative_to(classes).as_posix()), path.read_bytes())
    with (zipfile.ZipFile(original) as source, zipfile.ZipFile(probe) as extra,
          zipfile.ZipFile(target, 'w') as jar):
        metadata = json.loads(source.read('fabric.mod.json'))
        metadata['entrypoints']['server'].append('nano.SteadyProbe')
        metadata['mixins'].append('steady.mixins.json')
        if set(extra.namelist()).intersection(source.namelist()):
            raise RuntimeError('Probe would overwrite an existing class')
        for info in source.infolist():
            data = source.read(info)
            if info.filename == 'fabric.mod.json':
                data = json.dumps(metadata).encode()
            jar.writestr(info, data)
        for info in extra.infolist():
            jar.writestr(info, extra.read(info))
    return dict(version=metadata['version'], jar_sha256=sha(original),
                probe_sha256=sha(probe), probe_sources={s.name: sha(s) for s in SOURCES},
                wrapped_jar_sha256=sha(target))


def validate(data):
    ticks = data['tick']
    n = len(ticks)
    if n < 2 or len(data['ids']) != 1000 or len(set(data['ids'])) != 1000:
        raise RuntimeError('Missing ticks or actors')
    for key in ('game_time', 'end_ns', 'vanilla_ns', 'full_ns', 'probe_ns'):
        if len(data[key]) != n:
            raise RuntimeError(f'Incomplete {key}')
    for key in ('tick', 'game_time'):
        if any(x != data[key][0]+i for i, x in enumerate(data[key])):
            raise RuntimeError(f'Discontinuous {key}')
    times = data['end_ns']
    if any(b <= a for a, b in zip(times, times[1:])):
        raise RuntimeError('Non-monotonic completion time')
    if any(min(data[key]) <= 0 for key in ('vanilla_ns', 'full_ns', 'probe_ns')):
        raise RuntimeError('Nonpositive duration')
    start = 0
    for i, m in enumerate(data['minutes'], 1):
        end = m['end']
        boundary = times[0] + min(i*60, data['seconds'])*10**9
        if m['start'] != start or end <= start or not times[end-1] < boundary <= times[end]:
            raise RuntimeError(f'Invalid window {i}')
        for key in ('max_wait', 'max_gap', 'decisions'):
            if len(m[key]) != 1000 or min(m[key]) < 0:
                raise RuntimeError(f'Invalid {key} in minute {i}')
        if m['failures'] or m['predictions'] <= 0 or m['applied'] <= 0:
            raise RuntimeError(f'Inference failure or no progress in minute {i}')
        start = end
    if start != n-1 or len(data['minutes']) != (data['seconds']+59)//60:
        raise RuntimeError('Incomplete window')
    before, after = data.get('sched_before'), data.get('sched_after')
    data['server_thread_scheduler'] = scheduler_cost(
        (0, *before) if before else None, (0, *after) if after else None, n-1)


class SteadyBench(Bench):
    def measure(self, lab, report, output):
        self.expected.update(budget='48', limit='96')
        self.run(report, output)
        print('Steady measurement', report['steady_seconds'], 'seconds', flush=True)
        before = self.stats(1000)
        self.send('measure_steady', 'say steady_requested')
        ready = False
        for line in self.proc.stdout:
            self.log.write(line)
            if 'STEADY_PROBE_READY' in line:
                ready = True
            if 'steady_requested' in line:
                break
        if not ready:
            raise RuntimeError('Probe failed to initialize')
        self.wait('STEADY_PROBE_DONE')
        data = json.loads((lab / 'steady.json').read_text())
        data.update(initial_stats=before, final_stats=self.stats(1000))
        report['steady'] = data
        output.write_text(json.dumps(report)+'\n')
        if data['seconds'] != report['steady_seconds']:
            raise RuntimeError('Incorrect steady duration')
        check_floor(before, data['final_stats'])
        validate(data)
        output.write_text(json.dumps(report)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=ROOT / 'build/nano.jar')
    parser.add_argument('--label', default='current')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--seconds', type=int, default=600)
    options = parser.parse_args()
    if not 1 <= options.seconds <= 3600:
        parser.error('Use 1..3600 steady seconds')
    output = options.output or BUILD / f'benchmark-{options.label}.json'
    if output.suffix != '.json':
        parser.error('Use a .json output filename')
    BUILD.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='run-', dir=BUILD) as folder:
        lab = Path(folder)
        prepare(lab, options.jar)
        settings = lab / 'jepa/settings.json'
        config = json.loads(settings.read_text())
        config.update(profile='AUTO', budget=48, workers=1, limit=96, memory='OFF')
        settings.write_text(json.dumps(config))
        report = dict(label=options.label, counts=COUNTS+(1000,), mode='FULL', profile='auto',
                      workers=1, players=0, seed=SEED, memory='off', social='off', scene=SOCIAL_SCENE,
                      warmup=WARMUP, ticks_per_sample=BLOCK, realtime_seconds=20,
                      steady_seconds=options.seconds, runs=[], model_sha256=sha(lab/'jepa/active.bin'),
                      **install(lab))
        print('Starting', report['version'], output, flush=True)
        args = [JDK / 'java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2',
                '-Djepa.social=off', f'-Djava.io.tmpdir={lab}', f'-Dsteady.seconds={options.seconds}']
        if (lab / 'mods/workspace_proxy.jar').is_file():
            args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
        with output.with_suffix('.log').open('w', buffering=1) as log:
            proc = subprocess.Popen([*args, '-jar', 'fabric-server-launch.jar', 'nogui'], cwd=lab,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            bench = SteadyBench(proc, log)
            try:
                bench.measure(lab, report, output)
            finally:
                if proc.poll() is None:
                    bench.send('stop')
                    for line in proc.stdout:
                        log.write(line)
                if proc.wait():
                    raise RuntimeError(f'Server failed, see {log.name}')
        print('PASS', output, flush=True)


if __name__ == '__main__':
    main()
