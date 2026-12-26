"""Single-seed mirrored social regression, separate from the four-world efficacy trial.

Three sequential mode runs, followed by save/reload and rebirth on a private
server. Add --verify to rebuild the evidence from the raw trials and life logs.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

import core_behavior as core
import herd_benchmark as bench
import herd_report as herd
import herd_window as windows
from herd_report import check, compact, digest
import scale_test as scale
import social_life as life

ROOT = scale.ROOT
SEED = windows.SEED
MODES = bench.MODES


def sources():
    windows.provenance()  # Verify frozen source, driver and window specialization.
    main = bench.PROBE.read_text().replace('class HerdProbe', 'class MainProbe')
    main = main.replace('"herdprobe"', '"mainprobe"').replace('"herd.json"', '"main.json"')
    return {'HerdProbe.java': windows.fixture(), 'MainProbe.java': main}


class Probes:
    def __init__(self, root):
        self.jar = root/'herd.jar'

    def compile(self, jar):
        root = self.jar.parent
        classes = root/'probe'
        files = []
        for name, source in sources().items():
            files.append(root/name)
            files[-1].write_text(source)
        cp = f"{jar}:{ROOT}/build/cp/*:{ROOT}/server/libraries/net/fabricmc/fabric-loader/0.20.1/*"
        subprocess.run([ROOT/'tools/jdk/bin/javac', '--release', '25', '-proc:none',
                        '-cp', cp, '-d', classes, *files], check=True)
        with zipfile.ZipFile(self.jar, 'w') as mod:
            mod.writestr('fabric.mod.json', json.dumps(dict(schemaVersion=1, id='herd_probe',
                version='1.0.0', environment='server', depends={'mc_jepa_nano':'*'},
                entrypoints={'server':['nano.HerdProbe','nano.MainProbe']})))
            for path in classes.rglob('*.class'):
                mod.write(path, str(path.relative_to(classes)))

    def install(self, lab):
        shutil.copyfile(self.jar, lab/'mods/herd.jar')


def collect(root, jar):
    probes = Probes(root)
    probes.compile(jar)
    for mode in MODES:
        lab = root/f'{SEED}-{mode}'
        print('Social', SEED, mode, flush=True)
        with core.world(lab, jar, SEED, probes, social=mode) as b:
            # The timing windows run first with the original probe, arena and driver.
            bench.trial(b)
            check((lab/'herd.json').is_file(), 'missing window trace')
            core.bench.reset(b)
            # Each of the sixteen lower rooms contains one four-block pillar.
            bench.checked(b, [f'fill {x-1} 190 {z+1} {x+1} 193 {z+1} air'
                              for z in range(-60,61,40) for x in range(-60,61,40)])
            b.sprint(20)
            b.stats(0)
            bench.checked(b, ['mainprobe'])
            b.sprint(1480)
            check((lab/'main.json').is_file(), 'missing main trace')
    world = root/'life'
    world.mkdir()
    scale.prepare(world, jar)
    props = world/'server.properties'
    props.write_text(props.read_text().replace(f'server-port={scale.PORT}', f'server-port={life.PORT}')
                     + 'white-list=true\n')
    # social_life copies the saved world to a temporary child of LAB for its third boot.
    previous = life.LAB
    try:
        life.LAB = root
        record = life.metadata(world)
        life.run(world, record)
        life.check_lives(record)
    finally:
        life.LAB = previous
    core.write(world/'observed.json', record)


def life_pairs(log):
    records = [life.Life.parse(block) for block in log.split('life_stage') if '[JEPA] id=' in block]
    check(records and len(records) % 2 == 0, 'missing life sample')
    return [dict(subject=a, peer=b) for a,b in zip(records[::2], records[1::2])]


def lifecycle(root, jar_sha):
    world = root/'life'
    reunion, = root.glob('*/reunion')
    for lab in (world, reunion):
        core.runtime(lab, jar_sha, scale.SEED)
    report = life.metadata(world)
    check(report['version'] in ('0.9.1', '0.9.2', '0.9.3'), 'wrong life runtime')
    before = life_pairs((world/'before.log').read_text())
    after_log = (world/'after.log').read_text()
    after = life_pairs(after_log)
    again = life_pairs((reunion/'reunion.log').read_text())
    check('pending=1 {cow=1} deaths=1 queued=1 reborn=0' in after_log and
          'pending=0 {} deaths=1 queued=1 reborn=1' in after_log, 'missing rebirth queue evidence')
    check(1 <= len(before) <= 40 and len(after) == 6 and len(again) <= 61, 'invalid life rounds')
    report.update(before_restart=before[-1], encounter_rounds=len(before), after_restart=after[0],
                  after_rebirth=after[1], reunion=life.reunion_samples(again))
    life.record_contact(report, after[2:])
    check(report == json.loads((world/'observed.json').read_text()), 'life log mismatch')
    report['checks'] = life.check_lives(report)
    return report


def check_activity(mode, raw, previous=None):
    stats = dict(re.findall(r'(\w+)=(\S+)', raw))
    check(all(stats.get(k) == v for k,v in dict(core.CONTROL, social=mode).items()
              if k not in core.SOCIAL), 'wrong runtime controls')
    for key, enabled in [('predictions', True), ('social_observations', mode != 'off'),
                         ('social_bonds', mode != 'off'), ('social_alarms', mode == 'alarm')]:
        count = int(stats[key])
        check(count > (int(previous[key]) if previous else 0) if enabled else count == 0,
              f'unexpected {mode} activity for {key}')
    return stats


def check_response(row, mode):
    test = row['test']
    learned = mode != 'off' and test not in ('forget','stranger')
    alarm = mode == 'alarm'
    check(row['before'] == (6 if learned else 0), 'wrong familiarity')
    if test == 'forget' and mode != 'off':
        check(list(row['contact'].values()) == list(range(7)) + [5,4,3,2,1,0], 'missing decay')
    if test == 'reload':
        check(row['restored'] == row['before'], 'missing relationship after reload')
    if test in herd.CHOICE:
        check(row['target'] == (1 if learned else 2) and (row['x10'] > 0 if learned else row['x10'] < 0),
              'wrong choice or movement')
    if test in herd.CONTROL or not alarm:
        check(row['alarm'] is None, 'false alert')
    if test == 'pain':
        check(row['damage1'] == 'generic' and row['flee'] == 1, 'damage did not interrupt')
    if test == 'safe':
        check(row['flee'] is None, 'flee without danger')
    if test in herd.RISK + ('relay','chase','pulse') and alarm:
        check(row['publisher'] == row['alarm'] == row['sender'] == row['flee'] == 1
              and not row['initialSight'] and row['x10'] < 0, 'missing early escape')
    if test == 'relay':
        check(row['relayBond'] == row['relayStrength'] == (6 if learned else 0)
              and row['active'] == alarm and row['lastAlarm'] == (20 if alarm else 0)
              and row['published'] is None and row['forwarded'] is None
              and row['relayGoal'] in ('EXPLORE','GROUP'), 'invalid one-hop warning or expiry')


def main_trial(path, mode, previous):
    raw = json.loads(path.read_text())
    check(raw['mode'] == mode and raw['seed'] == SEED, 'wrong social trial')
    stats = check_activity(mode, raw['stats'], previous)
    check([(x['test'],x['side']) for x in raw['lanes']] == herd.LANES, 'missing mirror or lane')
    rows, start = [], []
    for lane in raw['lanes']:
        row = herd.lane_result(lane)
        check_response(row, mode)
        rows.append(dict(row, seed=SEED))
        start.append({k:lane[k] for k in ('test','side','x','y','z','start','preScans','visible',
                                         'seesPeer','seesWolf','peerSeesWolf','relayVisible')})
    ids = [s['id'] for lane in start for s in lane['start']]
    check(len(ids) == len(set(ids)), 'reused actor')
    return dict(seed=SEED, mode=mode, trace=digest(path), fixture=compact(start),
                timing=herd.timings(raw['ns']), stats=stats, results=rows)


def sensitivity(summary):
    # Avoid treating the pooled mix of always-hurt and never-hurt lanes as evidence.
    varying = {}
    for mode in MODES:
        result = summary[mode]
        expected = len(windows.DESIGN) if mode == 'alarm' else 0
        check(result['published'] == result['received'] == expected, 'window alarm response')
        varying[mode] = [k for k,v in result['windows'].items() if 0 < v['anyHurt'] < v['n']]
    return dict(mixed_injury_windows=varying,
                comparable_windows=sorted(set.intersection(*(set(x) for x in varying.values()))))


def report(root, jar):
    jar_sha = digest(jar)
    check(digest(scale.SERVER/'jepa/active.bin') == core.MODEL_SHA, 'wrong model')
    for name, source in sources().items():
        check(digest(root/name) == sha256(source.encode()).hexdigest(), 'changed probe')
    window = dict(windows.provenance(), jar=jar_sha, model=core.MODEL_SHA,
                  server=digest(scale.SERVER/'server.jar'), probeJar=digest(root/'herd.jar'), trials=[])
    trials = []
    for mode in MODES:
        lab = root/f'{SEED}-{mode}'
        core.runtime(lab, jar_sha, SEED)
        trial = windows.trial(root, mode, window)
        window['trials'].append(trial)
        trials.append(main_trial(lab/'main.json', mode, check_activity(mode, trial['stats'])))
    window['summary'] = windows.summary(window['trials'])
    windows.verify(window, jar_sha, core.MODEL_SHA)
    check(len({trial['fixture'] for trial in trials}) == 1, 'unpaired main scenarios')
    summary = herd.summary(trials)
    # This is a single paired block, outside the original four-world benefit protocol.
    del summary['herdBenefit']
    return dict(seed=SEED, modes=list(MODES), jar_sha256=jar_sha, model_sha256=core.MODEL_SHA,
                scope='single-world mirrored regression', efficacy='not established',
                main=dict(trials=trials, summary=summary), window=window,
                sensitivity=sensitivity(window['summary']), life=lifecycle(root, jar_sha))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    root, jar = args.output.resolve(), args.jar.resolve()
    if not args.verify:
        root.mkdir(parents=True)
        os.environ.update(TMPDIR=str(root), JAVA_TOOL_OPTIONS=f'-XX:TieredStopAtLevel=1 -Djava.io.tmpdir="{root}"')
        for key in ('JDK_JAVA_OPTIONS', '_JAVA_OPTIONS'):
            os.environ.pop(key, None)
        collect(root, jar)
    result = report(root, jar)
    if args.verify:
        check(json.loads((root/'summary.json').read_text()) == result, 'stale social report')
    else:
        core.write(root/'summary.json', result)
    print('PASS social regression', result['sensitivity'], result['efficacy'])


if __name__ == '__main__':
    main()
