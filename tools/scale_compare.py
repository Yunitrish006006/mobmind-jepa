"""Compare matched scale_test.py runs. Each pair keeps its own timings and tails."""
import argparse
import json
from fractions import Fraction
from pathlib import Path
import re
import statistics

SETTINGS = ('model_sha256', 'mode', 'profile', 'workers', 'memory', 'effective',
            'players', 'seed', 'scene', 'counts', 'warmup', 'ticks_per_sample', 'realtime_seconds')


def counters(window):
    work = window['worker_delta']
    submitted, rejected = work['submitted'], work['rejected']
    if submitted <= 0 or rejected < 0 or work['stale'] < 0:
        raise ValueError('invalid background counters')
    return (Fraction(100 * work['stale'], submitted), Fraction(100 * rejected, submitted + rejected))


def measure(data):
    if [r['actors'] for r in data['runs']] != data['counts']:
        raise ValueError('incomplete population sequence')
    timings, rates = {}, {}
    for stage in data['runs']:
        name = str(stage['actors'])
        samples = stage['samples']
        if stage['minimum_decisions'] < 1 or len(samples) != 3:
            raise ValueError('missing actor decisions or sprint samples')
        if any(int(s['stats']['failures']) for s in samples):
            raise ValueError('worker failure')
        timings[name] = statistics.median(s['mspt'] for s in samples)
        rates[name] = counters(stage)
    live = data['realtime']
    if live['actors'] != data['counts'][-1] or int(live['final_stats']['failures']):
        raise ValueError('invalid normal-speed window')
    match = re.search(r'P95: ([\d.]+)ms P99: ([\d.]+)ms\. Sample: 100\b', ' '.join(live['query']))
    if not match:
        raise ValueError('expected the last 100 server ticks')
    timings.update(P95=float(match[1]), P99=float(match[2]))
    if any(t <= 0 for t in timings.values()):
        raise ValueError('non-positive tick time')
    rates['live'] = counters(live)
    return timings, rates


def compare(old, new, *, memory_gate=False, model_gate=False):
    if memory_gate:
        # v0.6.1 predates the memory command. Only allow this intentional
        # difference for the documented OFF vs ADAPTIVE acceptance test.
        if (old['version'] != '0.6.1' or old['memory'] is not None or new['memory'] != 'adaptive'
                or old['profile'] != 'auto' or old['workers'] != 1
                or old['counts'] != [100, 300, 600, 1000] or old['realtime_seconds'] != 20):
            raise ValueError('invalid memory gate controls')

    if model_gate:
        trial = new.get('reload_trial', {})
        if (memory_gate or old.get('reload_trial') or old['jar_sha256'] != new['jar_sha256']
                or old['model_sha256'] == new['model_sha256'] or not trial.get('rolled_back')
                or trial.get('restored_sha256') != old['model_sha256']
                or trial.get('original_sha256') != old['model_sha256']
                or trial.get('original') == trial.get('candidate') or trial.get('post_rollback_predictions', 0) <= 0
                or old['counts'] != [100, 300, 600, 1000] or old['realtime_seconds'] != 20
                or old['profile'] != 'auto' or old['workers'] != 1):
            raise ValueError('invalid candidate controls or missing rollback')
        for run, arm in [(old,'original'), (new,'candidate')]:
            stats = [s['stats'] for stage in run['runs'] for s in stage['samples']]
            stats.append(run['realtime']['final_stats'])
            if any(s.get('model') != trial[arm] for s in stats):
                raise ValueError('model changed during measurement')
    for key in SETTINGS:
        if model_gate and key == 'model_sha256':
            continue
        if memory_gate and key == 'memory':
            continue
        if old[key] != new[key]:
            raise ValueError('unmatched setting: ' + key)
    before, base = measure(old)
    after, rates = measure(new)
    result = {
        'labels': [old['label'], new['label']],
        'ms_change_percent': {k: round((after[k] / before[k] - 1) * 100, 2) for k in before},
        'stale_change_pp': {k: round(float(rates[k][0] - base[k][0]), 3) for k in base},
        'rejected_change_pp': {k: round(float(rates[k][1] - base[k][1]), 3) for k in base},
        'observed_tps': [round(d['realtime']['observed_tps'], 2) for d in (old, new)],
    }

    if memory_gate or model_gate:
        # Compare unrounded values. A fast average cannot excuse a tail regression.
        result['over_10_percent'] = [key for key in before if Fraction(str(after[key])) * 10 > Fraction(str(before[key])) * 11]
        result['over_2_pp'] = [f'{key}/{name}' for key in base
                               for i, name in enumerate(('stale', 'rejected'))
                               if rates[key][i] - base[key][i] > 2]
        result['cost_pass'] = not (result['over_10_percent'] or result['over_2_pp'])
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--memory-gate', action='store_true', help='compare v0.6.1 with ADAPTIVE under the v0.7 load criteria')
    parser.add_argument('--model-gate', action='store_true', help='compare a candidate with rollback to matched original')
    args = parser.parse_args()
    try:
        print(json.dumps(compare(json.loads(args.baseline.read_text()),
                                 json.loads(args.candidate.read_text()),
                                 memory_gate=args.memory_gate, model_gate=args.model_gate), indent=2))
    except (KeyError, ValueError, OSError) as error:
        parser.error(str(error))
