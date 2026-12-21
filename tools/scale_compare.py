"""Compare matched scale_test.py runs. Each pair keeps its own timings and tails."""
import argparse
import json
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
    return (100 * work['stale'] / submitted, 100 * rejected / (submitted + rejected))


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


def compare(old, new):
    for key in SETTINGS:
        if old[key] != new[key]:
            raise ValueError('unmatched setting: ' + key)
    before, base = measure(old)
    after, result = measure(new)
    return {
        'labels': [old['label'], new['label']],
        'ms_change_percent': {k: round((after[k] / before[k] - 1) * 100, 2) for k in before},
        'stale_change_pp': {k: round(result[k][0] - base[k][0], 3) for k in base},
        'rejected_change_pp': {k: round(result[k][1] - base[k][1], 3) for k in base},
        'observed_tps': [round(d['realtime']['observed_tps'], 2) for d in (old, new)],
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(compare(json.loads(args.baseline.read_text()),
                                 json.loads(args.candidate.read_text())), indent=2))
    except (KeyError, ValueError, OSError) as error:
        parser.error(str(error))
