"""Paired core behavior gate for two JARs with one shared planner, social disabled.

Run once on an idle host (loopback 25584 and 25568), then add --verify to
recompute the result from the raw labs without starting any server.
"""
import argparse
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Timer

import behavior_benchmark as bench
from behavior_benchmark import ROOT, require
import completion_test as completion
from compare_species import EXPECTED, digest
from scale_test import Bench, prepare, SERVER
from social_cost import SOCIAL
from steady_report import BASE, MODEL as MODEL_SHA

SEEDS = (7801, 7802, 7803)
BUILDS = ('baseline', 'candidate')
SUITES = ('basic', 'challenge')
MODEL = '1797769274401/planner'
OFF = dict(social='off', **dict.fromkeys(SOCIAL, '0'))
CONTROL = dict(EXPECTED, **OFF, model=MODEL, food_search='off', hunt_search='off', wolf_skills='off')
TIER = ('v0.5 settings migration and low-load AUTO',
        'all 20 cows get repeated decisions under budget 1',
        'urgent damage preempts remote scheduling',
        'performance profile and budget survive mode switch',
        'full performance profile keeps original species settings',
        'collection pins full fidelity and records five-tick JEP2 pairs',
        'custom performance settings survive server restart')


def write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')


def inputs(jars):
    hashes = {key: digest(jars[key]) for key in BUILDS}
    require(hashes['baseline'] == BASE and hashes['candidate'] != BASE, 'wrong baseline or identical JARs')
    require(digest(SERVER/'jepa/active.bin') == MODEL_SHA, 'wrong shared planner')
    return hashes


def runtime(lab, jar, seed):
    props = (lab/'server.properties').read_text().splitlines()
    require(f'level-seed={seed}' in props and 'server-ip=127.0.0.1' in props, 'wrong world')
    require(digest(lab/'mods/nano.jar') == jar and
            digest(lab/'jepa/active.bin') == MODEL_SHA, 'wrong JAR or weights')


@contextmanager
def world(lab, jar, seed, probe, *, social=None):
    lab.mkdir(parents=True)
    prepare(lab, jar)
    probe.install(lab)
    props = lab/'server.properties'
    settings = dict(line.split('=', 1) for line in props.read_text().splitlines())
    settings.update({'level-seed':seed, 'server-port':25584, 'white-list':'true'})
    if probe is bench or social is not None:
        settings['difficulty'] = 'normal'
    props.write_text(''.join(f'{k}={v}\n' for k,v in settings.items()))
    command = [ROOT/'tools/jdk/bin/java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
    if social is not None:
        command.append('-Djepa.social=' + social)
    if (lab/'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (lab/'server.log').open('w', buffering=1) as log, subprocess.Popen(
            command, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        b = Bench(proc, log)
        timer = Timer(480, proc.kill)
        timer.start()
        try:
            b.expected.update(OFF if social is None else dict(social=social))
            yield b
        finally:
            try:
                if proc.poll() is None:
                    b.send('stop')
                out, _ = proc.communicate(timeout=40)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                proc.kill()
                out, _ = proc.communicate()
            finally:
                timer.cancel()
            log.write(out)
    require(proc.returncode == 0, f'server shutdown failed in {lab}')


def collect(lab, jar, seed):
    controls = {}
    with world(lab, jar, seed, bench) as b:
        bench.warmup(b)
        b.expected.update(CONTROL)
        bench.query(b, 'jepa mode', '[JEPA] mode=FULL chance=0% pending=0')
        bench.query(b, 'jepa memory', '[JEPA] memory_mode=off')
        for suite in SUITES:
            challenge = suite == 'challenge'
            if challenge:
                bench.reset(b)
                # Erase old food and walls in the reused lanes, as in compare_species.
                bench.checked(b, [f'fill {c["x"]-6} 189 {c["z"]-9} {c["x"]+6} 199 {c["z"]+9} air'
                                  for c in bench.matrix(seed, True)])
            cases = bench.arena(b, seed, challenge)
            controls[suite] = {}
            for arm in (bench.ARMS if seed % 2 else bench.ARMS[::-1]):
                bench.reset(b)
                path = lab/f'{suite}-{arm}.json'
                count, before, after = bench.trial(b, lab, cases, arm, path)
                controls[suite][arm] = dict(before=before, after=after, sha256=digest(path))
                print(lab.name, suite, arm, 'predictions', count, flush=True)
    write(lab/'controls.json', controls)


def interrupt(lab, jar):
    with world(lab, jar, 6301, completion) as b:
        completion.arena(b)
        completion.interruption(b, lab)
        stats = b.stats(100)
    write(lab/'controls.json', dict(stats=stats, sha256=digest(lab/'interruption.json')))


def tier(root, jar):
    # capture.py resolves paths relative to itself and links mods at import.
    # Stage its existing entry point in a private project with the candidate.
    for name in ('server', 'build', 'tools'):
        (root/name).mkdir(parents=True)
    prepare(root/'server', jar)
    (root/'tools/jdk').symlink_to(ROOT/'tools/jdk', target_is_directory=True)
    for name in ('capture', 'rebirth_test', 'needs_test', 'tier_test'):
        shutil.copyfile(ROOT/f'tools/{name}.py', root/f'tools/{name}.py')
    with (root/'tier.log').open('w') as log:
        subprocess.run([sys.executable, '-E', '-B', 'tools/tier_test.py'],
                       cwd=root, check=True, stdout=log, stderr=subprocess.STDOUT, timeout=600)
    write(root/'controls.json', dict(sha256=digest(root/'tier.log')))


def read_tier(root, jar):
    path = root/'tier.log'
    require(digest(path) == json.loads((root/'controls.json').read_text())['sha256'], 'changed tier log')
    lab, = (root/'build').glob('rebirth-*')
    runtime(lab, jar, 3201)
    indexed = 0
    for name in ('before.log', '3201.log'):
        lines = [line for line in (lab/name).read_text().splitlines() if '[JEPA] profile=' in line]
        require(lines, 'missing tier performance samples')
        for line in lines:
            stats = dict(re.findall(r'(\w+)=(\S+)', line))
            check_off(stats)
            require(stats.get('spatial') == 'auto', 'tier did not use automatic spatial queries')
            if name == 'before.log':
                require(stats.get('spatial_mismatch') == '0', 'tier spatial mismatch')
                indexed = max(indexed, int(stats['spatial_indexed']))
    require(indexed > 0, 'no indexed queries in initial tier run')
    passes = [line[5:] for line in path.read_text().splitlines() if line.startswith('PASS ')]
    require(len(passes) == len(TIER), 'incomplete tier run')
    message, count = passes[5].rsplit(' ', 1)
    passes[5] = message
    require(tuple(passes) == TIER and 160 <= int(count) <= 220, 'invalid tier results')
    return dict(checks=passes, cow_rows=int(count), peak_spatial_indexed=indexed)


def tier_retry(root, jar):
    # Keep all failed logs and the original recording in place. Never use
    # this path to replace a completed trial or mix different JARs.
    old = root/'tier'
    require(not (root/'summary.json').exists() and not (old/'controls.json').exists()
            and not (root/'tier-retry').exists(), 'tier retry requires an incomplete run')
    lab, = (old/'build').glob('rebirth-*')
    runtime(lab, digest(jar), 3201)
    require('AssertionError:' in (old/'tier.log').read_text(), 'missing failed tier evidence')
    tier(root/'tier-retry', jar)


def tier_result(root, jar):
    if not (root/'tier-retry').exists():
        return read_tier(root/'tier', jar)
    old = root/'tier'
    require(not (old/'controls.json').exists(), 'unexpected duplicate tier run')
    lab, = (old/'build').glob('rebirth-*')
    runtime(lab, jar, 3201)
    result = read_tier(root/'tier-retry', jar)
    result['previous_failed_log_sha256'] = digest(old/'tier.log')
    return result


def check_off(stats):
    require(all(stats.get(k) == v for k,v in OFF.items()), 'social must be off with zero activity')


def read_interrupt(lab, jar):
    runtime(lab, jar, 6301)
    controls = json.loads((lab/'controls.json').read_text())
    check_off(controls['stats'])
    require(all(controls['stats'].get(k) == v for k,v in dict(CONTROL, actors='100').items()),
            'invalid interruption settings')
    require(int(controls['stats']['predictions']) > 0, 'missing interruption inference')
    path = lab/'interruption.json'
    require(digest(path) == controls['sha256'], 'changed interruption samples')
    data = json.loads(path.read_text())
    require(all(r['steps'] == 40 and r['cpu'] > 0 and r['health'] > 0 for r in data),
            'incomplete interruption observations')
    return completion.verify_interruption(data)


def read_trial(lab, controls, suite, arm, cases):
    path = lab/f'{suite}-{arm}.json'
    require(digest(path) == controls['sha256'], 'changed observations')
    before, after = controls['before'], controls['after']
    for stage in (before, after):
        require(all(stage.get(k) == v for k,v in CONTROL.items()), 'invalid trial settings')
    require(int(before['actors']) == len(cases) + sum(bool(c['other']) for c in cases),
            'wrong starting population')
    delta = int(after['predictions']) - int(before['predictions'])
    require(int(before['predictions']) >= 0 and (delta > 0 if arm == 'model' else delta == 0),
            'invalid model control')
    return json.loads(path.read_text()), delta


def health(samples):
    # Include the full observation window, even after task completion.
    counters = ('scans','hits','bites','changed','eating','resting')
    for i, s in enumerate(samples):
        require(all(type(s[k]) is bool for k in
                    ('ground','foodSeen','nativeSkill','unsafe','managed','targetFrozen')), 'invalid flag')
        require(s['hp'] >= 0 and s['targetHealth'] >= 0 and s['targetShift'] >= 0, 'negative observation')
        require(all(type(s[k]) in (int, float) and math.isfinite(s[k])
                    for k in ('x','y','z','hp','targetShift','targetHealth')), 'invalid observation')
        require(all(type(s[k]) is int and s[k] >= 0
                    for k in ('tick','hunger','fatigue',*counters)),
                'invalid counter')
        require(not i or all(s[k] >= samples[i-1][k] for k in counters), 'decreasing counter')
    return dict(injured=any(s['hp'] < samples[0]['hp'] for s in samples),
                died=any(s['hp'] <= 0 for s in samples),
                fixture_died=samples[0]['targetHealth'] > 0 and any(s['targetHealth'] <= 0 for s in samples))


def read_world(lab, jar, seed, suite):
    runtime(lab, jar, seed)
    controls = json.loads((lab/'controls.json').read_text())
    require(tuple(controls) == SUITES and tuple(controls[suite]) ==
            (bench.ARMS if seed % 2 else bench.ARMS[::-1]), 'invalid suite or arm order')
    cases = bench.matrix(seed, suite == 'challenge')
    data, predictions = {}, {}
    for arm in bench.ARMS:
        data[arm], predictions[arm] = read_trial(lab, controls[suite][arm], suite, arm, cases)
    rows = []
    for row in bench.scored_pairs(data, seed, suite == 'challenge', cases=cases):
        for arm in bench.ARMS:
            samples = data[arm][str(row['lane'])]['samples']
            bench.check_rotation(row, samples[0])
            row[arm].update(health(samples))
            if arm == 'rules':
                require(samples[-1]['changed'] == 0, 'model influenced rules')
        row['initial'] = samples[0]
        rows.append(row)
    return rows, predictions


def compare(rows):
    expected = [(seed, c['species'], c['task']) for seed in SEEDS
                for challenge in (False, True) for c in bench.matrix(seed, challenge)]
    require([(r['seed'],r['species'],r['task']) for r in rows] == expected, 'incomplete paired matrix')
    summary, failures = {}, []
    for species in bench.SPECIES:
        trials = [r for r in rows if r['species'] == species]
        summary[species] = {}
        for arm in bench.ARMS:
            result = dict(count=len(trials))
            for build in BUILDS:
                outcomes = [r[build][arm] for r in trials]
                counts = {k: sum(o[k] for o in outcomes) for k in ('success','injured','died','fixture_died')}
                for key, tasks in [('ate', ('contact','forage','search')), ('escaped', ('flee',)),
                                   ('hunted', ('hunt','occluded'))]:
                    counts[key] = sum(r[build][arm]['success'] for r in trials if r['task'] in tasks)
                result[build] = counts
            delta = {k: result['candidate'][k] - v for k,v in result['baseline'].items()}
            result['delta'] = delta
            if (not result['baseline']['success'] or
                    any(delta[k] < 0 for k in ('success', 'ate', 'escaped', 'hunted')) or
                    delta['injured'] > 0 or delta['died'] > 0):
                failures.append(dict(species=species, arm=arm, **result))
            summary[species][arm] = result
    return summary, failures


def report(root, jars):
    hashes = inputs(jars)
    rows, runs = [], []
    for seed in SEEDS:
        for suite in SUITES:
            data, predictions = {}, {}
            for build in BUILDS:
                data[build], predictions[build] = read_world(root/build/str(seed), hashes[build], seed, suite)
            runs.append(dict(seed=seed, suite=suite, predictions=predictions))
            for old, new in zip(data['baseline'], data['candidate'], strict=True):
                pair = {k:v for k,v in old.items() if k not in bench.ARMS}
                require(pair == {k:v for k,v in new.items() if k not in bench.ARMS}, 'unmatched starts')
                del pair['initial']
                for build, row in zip(BUILDS, (old, new)):
                    pair[build] = {arm:row[arm] for arm in bench.ARMS}
                rows.append(pair)
    summary, failures = compare(rows)
    return dict(passed=not failures, failures=failures, jar_sha256=hashes,
                model_sha256=digest(SERVER/'jepa/active.bin'), settings=CONTROL, seeds=list(SEEDS),
                ticks=bench.TICKS, deadlines=bench.LIMIT, runs=runs, summary=summary, pairs=rows,
                interruption=read_interrupt(root/'interruption', hashes['candidate']),
                tier=tier_result(root, hashes['candidate']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--verify', action='store_true')
    action.add_argument('--retry-tier', action='store_true', help='rerun only a failed tier fixture')
    action.add_argument('--assemble', action='store_true', help='build a missing report offline')
    args = parser.parse_args()
    root = args.output.resolve()
    jars = {build: getattr(args, build).resolve() for build in BUILDS}
    if not args.verify and not args.assemble:
        inputs(jars)
        os.environ.update(TMPDIR=str(root), JAVA_TOOL_OPTIONS=f'-XX:TieredStopAtLevel=1 -Djava.io.tmpdir="{root}"')
        for key in ('JDK_JAVA_OPTIONS', '_JAVA_OPTIONS'):
            os.environ.pop(key, None)
    if args.retry_tier:
        tier_retry(root, jars['candidate'])
    elif args.assemble:
        require(not (root/'summary.json').exists(), 'use --verify for existing reports')
    elif not args.verify:
        root.mkdir(parents=True)
        for seed in SEEDS:
            for build in (BUILDS if seed % 2 else BUILDS[::-1]):
                print(seed, build, flush=True)
                collect(root/build/str(seed), jars[build], seed)
        interrupt(root/'interruption', jars['candidate'])
        tier(root/'tier', jars['candidate'])
    result = report(root, jars)
    if not args.verify:
        write(root/'summary.json', result)
    else:
        require(json.loads((root/'summary.json').read_text()) == result,
                'summary disagrees with raw observations')
    print(json.dumps(result['summary']))
    require(result['passed'], f"behavior regressions: {result['failures']}")


if __name__ == '__main__':
    main()
