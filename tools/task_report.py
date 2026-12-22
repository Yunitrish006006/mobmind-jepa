"""Reduce task labs without mixing warmups, pooling rates or ignoring failed costs."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from completion_test import BARRIERS, LIMIT, MODES, shortest, summarize, verify_intent, verify_interruption
from survival_trials import DEADLINES, SCENES, score, summary


def check(ok, why):
    if not ok:
        raise ValueError(why)


def navigation(lab, modes, report):
    meta = json.loads((lab/'completion.json').read_text())
    check_hashes(meta, report)
    cases = defaultdict(list)
    order = [(scenario, mode) for scenario in BARRIERS for mode in modes+modes[::-1]]
    check([(r['case'], r['mode']) for r in meta['trials']] == order, 'Missing or unordered runs')
    reference = None
    for seq, row in enumerate(meta['trials']):
        case, mode = order[seq]
        data = json.loads((lab/f'{seq}-{case}-{mode}.json').read_text())
        check(row['length']==(22 if case=='long' else 14) and row['ticks']==LIMIT, 'Different course')
        route = shortest(case, row['length'])
        ids = {r['uuid'] for r in data}
        if reference is None:
            reference = ids
        check(ids==reference, 'Mismatched herd')
        if modes==MODES:
            verify_intent(data, mode)
        check(len(data) == len({r['uuid'] for r in data}) == 100, 'Expected 100 unique cows')
        check(all(r['ticks'] == LIMIT and r['steps'] == (r['arrival'] or LIMIT)
                  and r['cpu'] > 0 and (not r['arrival'] or r['path']+.0001 >= route)
                  for r in data), 'Invalid timer or path')
        if mode in ('off', 'on'):
            check(all(r['firstReturn'] > 0 for r in data), 'Missing RETURN intent')
        check(all(row[k] == v for k, v in summarize(data, route).items()), 'Run summary mismatch')
        cases[case, mode].extend(data)
    for (case, mode), data in cases.items():
        check(set(Counter(r['uuid'] for r in data).values()) == {2}, 'Unpaired cow')
        route = shortest(case, 22 if case == 'long' else 14)
        report['by_case'].setdefault(case, {})[mode] = summarize(data, route)
    report['runs'].extend(meta['trials'])


def check_hashes(meta, report):
    for key in ('jar_sha256', 'model_sha256'):
        check(report.setdefault(key, meta[key]) == meta[key], 'Unmatched builds')


def survival(lab, timed, report):
    meta = json.loads((lab/'survival.json').read_text())
    check_hashes(meta, report)
    check(meta['deadline_ticks'] == DEADLINES, 'Different survival windows')
    for key in ('settings', 'scenarios', 'criteria', 'arena', 'sample_ticks', 'limitations'):
        check(report.setdefault(key, meta[key]) == meta[key], 'Different survival inputs')
    expected = Counter((scene, mode) for scene in SCENES for mode in ('off','on'))
    check(Counter((r['scene'],r['navigation']) for r in meta['trials']) == expected,
          'Incomplete survival runs')
    for t in meta['trials']:
        scene = t['scene']
        check(sorted(r['case'] for r in t['results']) == [1,2,3,4,5], 'Missing layout')
        check(summary(t) == t['summary'], 'Survival summary mismatch')
        for r in t['results']:
            samples = r.pop('samples')
            check([s['tick'] for s in samples] == list(range(0, DEADLINES[scene]+1, meta['sample_ticks'])),
                  'Missing observation')
            check(all(r[k] == v for k,v in score(scene, samples).items()), 'Scoring mismatch')
            check(timed == ('subject_cpu_ns' in r), 'Missing timing')
            if scene == 'escape':
                r['death_tick'] = next((s['tick'] for s in samples if s['cow']['health']==0),None)
            r['initial'] = samples[0]
            r['last'] = samples[-1]
        t['timed'] = timed
        report['runs'].append(t)


def destination(lab, checks, output, timed=None):
    meta = json.loads((lab/'completion.json').read_text())
    extra = json.loads((checks/'completion.json').read_text())
    nav = dict(by_case={}, runs=[], task=meta['task'], isolation=meta['isolation'],
               cpu='serverAiStep CPU ms through first arrival or timeout, path in horizontal blocks, times in ticks')
    navigation(lab, MODES, nav)
    check_hashes(extra, nav)
    interruption = verify_interruption(json.loads((lab/'interruption.json').read_text()))
    check(interruption==meta['interruption'], 'Interruptions differ')
    nav['interruption'] = interruption
    for key, state in [('budget','ARRIVED'),('sealed','STALLED')]:
        data=json.loads((checks/(key+'.json')).read_text())
        verify_intent(data, 'travel')
        check(len(data)==len({r['uuid'] for r in data})==100 and
              all(r['state']==state and r['ticks']==300 for r in data), key)
        stats=extra[key]
        if key=='sealed':
            check(stats==dict(count=len(data),max_stopped_tick=max(r['stoppedAt'] for r in data),
                              max_searches=max(r['attempts'] for r in data),
                              partial=sum(r['partial'] for r in data)), 'Sealed summary differs')
        else:
            check(stats['arrived']==len(data) and stats['max_wait']>0 and stats['recorded']==stats['dropped']==0,
                  'Missing recording or scheduling verification')
        nav[key]=stats
    output.mkdir(parents=True,exist_ok=True)
    if timed:
        tasks = dict(runs=[])
        survival(timed, True, tasks)
        check_hashes(tasks, nav)
        (output/'survival.json').write_text(json.dumps(tasks, indent=2)+'\n')
    (output/'destination.json').write_text(json.dumps(nav, indent=2)+'\n')
    for case, modes in nav['by_case'].items():
        print(case, {k:(m['arrived'],m['goals'],m['conflicts']) for k,m in modes.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+', type=Path, help='completion lab, checks lab, output directory')
    parser.add_argument('--survival', type=Path, help='also check and save a separate timed survival lab')
    options = parser.parse_args()
    paths = options.paths
    if len(paths)==3:
        return destination(*paths, timed=options.survival)
    if options.survival:
        parser.error('--survival is for fixed destination reports')
    if len(paths)!=5:
        parser.error('Expected three paths, or five paths for archived 0.7.6 reports')
    args = argparse.Namespace(**dict(zip(('navigation','exact','survival','timed','output'),paths)))
    nav = dict(by_case={}, runs=[], note='CPU in ms; path and closest in horizontal blocks; times in ticks')
    navigation(args.navigation, ('vanilla','off','on'), nav)
    navigation(args.exact, ('exact',), nav)
    tasks = dict(runs=[])
    survival(args.survival, False, tasks)
    survival(args.timed, True, tasks)
    check_hashes(tasks, nav)
    starts = {}
    for t in tasks['runs']:
        for r in t['results']:
            key = t['scene'], r['case']
            check(starts.setdefault(key, r['initial']) == r['initial'], 'Different start state')
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in (('completion', nav), ('survival', tasks)):
        (args.output/f'{name}.json').write_text(json.dumps(data, indent=2)+'\n')
    for case, modes in nav['by_case'].items():
        print(case, {k:(m['near'],m['arrived'],m['goals']) for k,m in modes.items()})
    for scene in SCENES:
        for mode in ('off','on'):
            rows = [r for t in tasks['runs'] if t['scene']==scene and t['navigation']==mode for r in t['results']]
            times = [r['completion_tick'] for r in rows if r['success']]
            print(scene, mode, len(times), '/', len(rows), median(times) if times else None)


if __name__ == '__main__':
    main()
