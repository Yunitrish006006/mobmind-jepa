"""Recompute the v0.9.0 cow benchmark from the off, familiar and alarm reports."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re

if __package__:
    from . import scale_compare, scale_test
else:
    import scale_compare
    import scale_test

MODES = ('off', 'familiar', 'alarm')
SOCIAL = ('social_observations', 'social_bonds', 'social_alarms')
PLAN = dict(version='0.9.0', mode='FULL', profile='auto', memory='off', workers=1,
            effective=dict(profile='AUTO', workers=1, budget=48, limit=96),
            players=0, seed=6301, scene=scale_test.SOCIAL_SCENE,
            counts=[100, 300, 600, 1000], warmup=200, ticks_per_sample=160, realtime_seconds=20)


def workload(stage, mode, model):
    live = 'final_stats' in stage
    first = stage['initial_stats']
    snapshots = [stage['final_stats']] if live else [s['stats'] for s in stage['samples']]
    if live:
        ticks = stage['elapsed_ticks']
        seconds = stage['wall_seconds']
        if not (19.99 <= seconds <= 22 and ticks >= 100 and stage['observed_tps'] == ticks / seconds):
            raise ValueError('invalid real-time interval')
    else:
        ticks = sum(s['elapsed_ticks'] for s in stage['samples'])
        if any(s['elapsed_ticks'] < 160 or not 0 < s['mspt'] < math.inf for s in stage['samples']):
            raise ValueError('invalid sprint duration')
    expected = dict(social=mode, actors=str(stage['actors']), model=model, failures='0',
                    profile='AUTO', workers='1', budget='48', limit='96')
    previous = first
    for stats in [first, *snapshots]:
        if any(stats[key] != value for key, value in expected.items()):
            raise ValueError('unexpected runtime settings, population or worker failure')
        for key in (*SOCIAL, 'predictions', *scale_test.COUNTERS):
            if int(stats[key]) < 0 or int(stats[key]) < int(previous[key]):
                raise ValueError('negative or decreasing counter: ' + key)
        if int(stats['social_alarms']) or (mode == 'off' and any(int(stats[k]) for k in SOCIAL)):
            raise ValueError('unexpected social activity for this scene')
        previous = stats
    last = snapshots[-1]
    delta = scale_test.worker_delta(first, last)
    if delta != stage['worker_delta']:
        raise ValueError('background counters disagree with snapshots')
    changes = {key: int(last[key]) - int(first[key]) for key in ('predictions', *SOCIAL)}
    if changes['predictions'] <= 0 or (mode != 'off' and not changes['social_observations']):
        raise ValueError('missing prediction or observation work')
    return dict(elapsed_ticks=ticks, **changes, **delta)


def evaluate(run, mode):
    for key, value in dict(PLAN, social=mode).items():
        if run.get(key) != value:
            raise ValueError('unexpected control: ' + key)
    if 'reload_trial' in run or 'spatial' in run:
        raise ValueError('unexpected extra trial')
    model = run['runs'][0]['initial_stats']['model']
    if not model.endswith('/planner'):
        raise ValueError('missing active planner')
    times, rates = scale_compare.measure(run)
    if not all(math.isfinite(v) for v in times.values()) or times['P95'] > times['P99']:
        raise ValueError('invalid tick percentiles')
    work = {str(stage['actors']): workload(stage, mode, model) for stage in run['runs']}
    work['live'] = workload(run['realtime'], mode, model)
    if mode != 'off' and not sum(w['social_bonds'] for w in work.values()):
        raise ValueError('no new familiar bonds during measurement')
    for key, (stale, rejected) in rates.items():
        work[key].update(stale_pct=round(float(stale), 4), rejected_pct=round(float(rejected), 4))
    return times, rates, dict(model=model, ms=times, windows=work, tps=run['realtime']['observed_tps'])


def compare(off, familiar, alarm):
    result = {}
    for key in ('model_sha256', 'jar_sha256'):
        if not re.fullmatch('[0-9a-f]{64}', off[key]) or any(run[key] != off[key] for run in (familiar, alarm)):
            raise ValueError('missing or unmatched ' + key)
        result[key] = off[key]
    result['modes'] = {}
    for mode, run in zip(MODES, (off, familiar, alarm)):
        times, rates, summary = evaluate(run, mode)
        result['modes'][mode] = summary
        if mode == 'off':
            baseline, base_rates = times, rates
            continue
        if summary['model'] != result['modes']['off']['model']:
            raise ValueError('active model changed')
        diff = scale_compare.compare(off, run)
        diff['over_10_percent'] = [k for k in times if Fraction(str(times[k])) * 10 > Fraction(str(baseline[k])) * 11]
        diff['over_2_pp'] = [f'{k}/{name}' for k in rates for i, name in enumerate(('stale', 'rejected'))
                             if rates[k][i] - base_rates[k][i] > 2]
        diff['cost_pass'] = not (diff['over_10_percent'] or diff['over_2_pp'])
        summary['vs_off'] = diff
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for mode in MODES:
        parser.add_argument(mode, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(compare(*(json.loads(getattr(args, k).read_text()) for k in MODES)), indent=2))
    except (KeyError, IndexError, OSError, ValueError, RuntimeError, TypeError, ZeroDivisionError) as error:
        parser.error(str(error))
