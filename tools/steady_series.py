"""Run three 600 s loopback pairs. Repeat the same command to resume or recompute.

Start in an empty output directory. Each numbered attempt retains its raw JSON
and log. A successful steady_test exit seals the JSON before any scoring.
Stdout is the gate JSON. Exit 0 passes, 1 fails performance, 2 is a run error.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

if __package__:
    from . import steady_report as report
    from .scale_test import ROOT, SERVER
else:
    import steady_report as report
    from scale_test import ROOT, SERVER

LABELS = [f'{arm}{n}' for n in range(1, 4) for arm in ('control', 'candidate')]
RUNNER = ROOT/'tools/steady_test.py'
require = report.require


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(baseline, candidate):
    jars = [digest(baseline), digest(candidate)]
    require(jars[0] == report.BASE and jars[1] != report.BASE, 'wrong baseline or identical JARs')
    with zipfile.ZipFile(candidate) as jar:
        version = json.loads(jar.read('fabric.mod.json'))['version']
    require(version in ('0.9.1', '0.9.2'), 'unsupported candidate')
    model = digest(SERVER/'jepa/active.bin')
    require(model == report.MODEL, 'wrong planner')
    sources = {s.name: digest(s) for s in (ROOT/'tests/steady').glob('*.java')}
    require(set(sources) == {'SteadyProbe.java', 'SteadyStart.java'}, 'unexpected probe sources')
    return dict(jars=jars, versions=['0.9.0', version], model=model, sources=sources,
                runner=digest(RUNNER), scale=digest(ROOT/'tools/scale_test.py'),
                settings=digest(SERVER/'jepa/settings.json'))


def validate_identity(run, previous, plan):
    i = len(previous)
    require(run['label'] == LABELS[i] and run['jar_sha256'] == plan['jars'][i % 2]
            and run['version'] == plan['versions'][i % 2], 'wrong trial or JAR')
    require(run['probe_sources'] == plan['sources'] and run['model_sha256'] == plan['model'],
            'changed probe or model')
    if previous:
        require(run['probe_sha256'] == previous[0]['probe_sha256'], 'changed probe')
    if i >= 2:
        require(run['wrapped_jar_sha256'] == previous[i-2]['wrapped_jar_sha256'], 'wrapped JAR changed')


def validate(run, previous, plan):
    validate_identity(run, previous, plan)
    if previous:
        require(previous[-1]['steady']['end_ns'][-1] < run['steady']['end_ns'][0],
                'overlap or out-of-order runs')
    # Keep valid, poor results. Only structural errors interrupt collection.
    if len(previous) % 2:
        report.pair(previous[-1], run)
    else:
        require(all(run['steady'][key].get('cow_collision', 'off') == 'off'
                    for key in ('initial_stats', 'final_stats')), 'unexpected control experiment')
        report.audit(run)


def collect(output, jars, lock):
    plan = inputs(*jars)
    manifest = output/'series.json'
    if not any(output.iterdir()):
        with manifest.open('x') as f:
            json.dump(plan, f, indent=2)
    require(not manifest.is_symlink() and manifest.is_file() and report.read(manifest) == plan,
            'expected empty output or matching series.json')
    attempts = len(list(output.iterdir())) - 1
    runs = []
    number = 0
    while number < attempts or len(runs) < len(LABELS):
        require(len(runs) < len(LABELS), 'unexpected files after final pair')
        label = LABELS[len(runs)]
        number += 1
        folder = output/f'{number:03}-{label}'
        raw = folder/f'{label}.json'
        seal = folder/'sha256'
        if number > attempts:
            require(inputs(*jars) == plan, 'inputs changed during series')
            folder.mkdir()
            subprocess.run([sys.executable, '-B', RUNNER, '--jar', jars[len(runs) % 2],
                            '--label', label, '--seconds', '600', '--output', raw],
                           stdout=sys.stderr, check=True, pass_fds=(lock,))
            with seal.open('x') as f:
                f.write(digest(raw))
        require(folder.is_dir() and not folder.is_symlink(), f'missing or unexpected attempt {folder}')
        require(all(p in (raw, raw.with_suffix('.log'), seal) and p.is_file() and not p.is_symlink()
                    for p in folder.iterdir()), f'unexpected file in {folder}')
        if not seal.exists():
            # A killed writer may leave a sprint checkpoint or truncated JSON.
            # Never discard a full measurement with unconfirmed server shutdown.
            try:
                data = report.read(raw)
            except (FileNotFoundError, json.JSONDecodeError):
                continue
            require('steady' not in data, f'unconfirmed complete trial in {folder}')
            validate_identity(data, runs, plan)
            continue
        require(seal.read_text() == digest(raw), f'raw data changed in {folder}')
        run = report.read(raw)
        validate(run, runs, plan)
        runs.append(run)
    return report.gate(runs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('baseline', 'candidate', 'output'):
        parser.add_argument('--'+key, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        args.output.mkdir(parents=True, exist_ok=True)
        lock = os.open(args.output, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = collect(args.output, (args.baseline, args.candidate), lock)
        finally:
            os.close(lock)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result['performance_pass'] else 1
    except (OSError, subprocess.CalledProcessError, zipfile.BadZipFile, ValueError, KeyError,
            TypeError, IndexError, AttributeError, ArithmeticError) as error:
        print(f'Steady series error: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
