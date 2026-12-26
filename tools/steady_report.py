"""Audit independent 600s runs. Each paired comparison must pass on raw values."""
import argparse
from bisect import bisect_right
from fractions import Fraction
import gzip
import json
from pathlib import Path
import re
from uuid import UUID

if __package__:
    from . import scale_compare, social_cost
else:
    import scale_compare, social_cost

BASE = '2496fc7e019e153a992efa03b4e3588e9e3432f6f8b61da906859f6d21c5eebb'
MODEL = '39c0ea1a1c60e2db4382bbc524f6cfc5132fef50fd9a9bae9dac173b7e65c4f8'
CANDIDATES = ('0.9.1', '0.9.2', '0.9.3')
STALE_REASONS = ('schedule', 'reset', 'expired', 'collision', 'ground', 'yaw', 'distance',
                 'route', 'urgent', 'responsive', 'collecting', 'close')
NS = 1_000_000_000
MINUTE = 60 * NS
DURATION = 600 * NS


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    with (gzip.open(path, 'rt') if path.suffix == '.gz' else path.open()) as f:
        return json.load(f)


def minimum_ticks(times, width=MINUTE):
    # (t-width, t] loses one sample exactly when an old completion expires.
    # Include the initial window and every expiry, even during long stalls.
    start = times[0]
    require(times[-1] >= start + width, 'incomplete sliding window')
    result = bisect_right(times, start + width) - 1
    for i, t in enumerate(times[1:], 1):
        if t + width > times[-1]:
            break
        result = min(result, bisect_right(times, t + width) - i - 1)
    return result


def tails(values):
    ordered = sorted(values)
    return {f'P{p}': ordered[(len(ordered)*p-1)//100]/1e6 for p in (95, 99)}


def summarize(window):
    require(window['seconds'] == 600, 'expected 600 seconds')
    times = window['end_ns']
    n = len(times) - 1
    require(n > 0 and times[-2]-times[0] < DURATION <= times[-1]-times[0],
            'duration or end boundary mismatch')
    for key in ('end_ns', 'full_ns', 'vanilla_ns', 'probe_ns', 'game_time', 'tick'):
        values = window[key]
        require(len(values) == n+1 and all(type(x) is int for x in values), 'bad series '+key)
        if key in ('game_time', 'tick'):
            require(all(x == values[0]+i for i, x in enumerate(values)), 'missing '+key)
        elif key != 'end_ns':
            require(min(values[1:]) > 0, 'invalid duration '+key)
    require(all(0 < t <= b-a for t, a, b in zip(window['full_ns'][1:], times, times[1:])),
            'non-monotonic clock or overlapping ticks')
    require(all(v <= f for v,f in zip(window['vanilla_ns'][1:], window['full_ns'][1:])),
            'incomplete tick timing')
    ids = {str(UUID(int=(6301<<96)+(i<<64)+i*611957)) for i in range(1, 1001)}
    require(len(window['ids']) == 1000 and set(window['ids']) == ids, 'unexpected cow UUIDs')
    minutes = window['minutes']
    require(len(minutes) == 10, 'missing minute')
    rows, errors = [], []
    prev = 0
    for index, m in enumerate(minutes, 1):
        end = m['end']
        require(m['start'] == prev and prev < end <= n and
                times[end-1]-times[0] < index*MINUTE <= times[end]-times[0],
                'wrong minute boundary')
        for key in ('decisions', 'max_wait', 'max_gap'):
            require(len(m[key]) == 1000 and all(type(x) is int and x >= 0 for x in m[key]),
                    'missing individual '+key)
        for key in ('submitted','completed','applied','stale','rejected','failures',
                    'batches','normal','priority','deferred','inflight','pending_ai','predictions'):
            require(type(m[key]) is int and m[key] >= 0, 'invalid '+key)
        require(min(m['submitted'],m['completed'],m['applied'],m['predictions']) > 0,
                'missing inference')
        ticks = end-prev
        prev = end
        decisions = sum(m['decisions'])
        require(decisions == m['normal'] + m['priority'], 'scheduler disagrees with actor decisions')
        # FAR cow interval <=40 plus at most ceil(1000/48) FIFO turns.
        if (min(m['decisions']) < 1 or max(m['max_gap']) > 61 or max(m['max_wait']) > 21
                or m['failures'] or m['normal'] > ticks*48):
            errors.append(f'minute {index} scheduling or worker failure')
        rows.append(dict(ticks=ticks, min_decisions=min(m['decisions']), decisions=decisions,
                         max_gap=max(m['max_gap']), max_wait=max(m['max_wait']),
                         applied_pct=100*m['applied']/m['submitted']))
    duration = times[-1]-times[0]
    slowest = minimum_ticks(times)
    ms = tails(window['full_ns'][1:])
    if n*NS*10 < 199*duration:
        errors.append('mean TPS')
    if slowest < 1170:
        errors.append('sliding TPS')
    if ms['P95'] > 50 or ms['P99'] > 100:
        errors.append('tick tails')
    costs = {}
    if window.get('sched_before') and window.get('sched_after'):
        for k, a, b in zip(('cpu_ms','wait_ms'), window['sched_before'], window['sched_after']):
            require(0 <= a <= b, 'invalid scheduler counters')
            costs[k] = (b-a)/n/1e6
    return dict(ticks=n, seconds=duration/NS, tps=n*NS/duration, min_60s_tps=slowest/60,
                ms=ms, vanilla_ms=tails(window['vanilla_ns'][1:]), **costs,
                gc_ms=window['gc_ms'], gc_count=window['gc_count'],
                probe_ms=sum(window['probe_ns'][1:])/n/1e6, minutes=rows, failures=errors)


def audit(run):
    for k, v in dict(social_cost.PLAN, social='off', model_sha256=MODEL).items():
        if k != 'version':
            require(run[k] == v, 'unexpected control '+k)
    require(not ('spatial' in run or 'reload_trial' in run), 'overridden defaults')
    require(re.fullmatch('[0-9a-f]{64}', run['jar_sha256']), 'invalid artifact digest')
    for key in ('probe_sha256', 'wrapped_jar_sha256'):
        require(re.fullmatch('[0-9a-f]{64}', run[key]), 'invalid '+key)
    require(run['steady_seconds'] == 600 and
            set(run['probe_sources']) == {'SteadyProbe.java', 'SteadyStart.java'}, 'unexpected probe')
    times, _ = scale_compare.measure(run)
    require(times['P95'] <= times['P99'], 'inverted percentiles')
    expected = 'off' if run['jar_sha256'] == BASE else 'auto'
    for stage in [*run['runs'], run['realtime']]:
        social_cost.workload(stage, 'off', '1797769274401/planner')
        for stats in [stage['initial_stats'], *[s['stats'] for s in stage.get('samples', [])],
                      *([stage['final_stats']] if 'final_stats' in stage else [])]:
            require(stats['floor'] == 'on' and stats['floor_mismatch'] == '0'
                    and int(stats.get('spatial_mismatch', 0)) == 0, 'collision parity')
            require(stats['spatial'] == expected, 'unexpected spatial mode')
    window = run['steady']
    first, last = window['initial_stats'], window['final_stats']
    for stats in (first, last):
        expected_stats = dict(social='off', actors='1000', model='1797769274401/planner',
                              failures='0', profile='AUTO', workers='1', budget='48', limit='96',
                              floor='on', floor_mismatch='0', spatial=expected,
                              **dict.fromkeys(social_cost.SOCIAL,'0'))
        require(all(stats[k] == v for k,v in expected_stats.items()) and
                int(stats.get('spatial_mismatch', 0)) == 0, 'invalid long-run configuration')
    if expected == 'auto':
        require(int(last['spatial_indexed']) > int(first['spatial_indexed']), 'inactive spatial index')
    if run['version'] in ('0.9.2', '0.9.3'):
        require(int(last['floor_section_scans']) > int(first['floor_section_scans']),
                'inactive section reads')
    if run['version'] == '0.9.3':
        causes = ['stale_'+key for key in STALE_REASONS]
        for stats in (first, last):
            require(sum(int(stats[k]) for k in causes) == int(stats['stale']),
                    'unaccounted stale results')
        require(all(int(last[k]) >= int(first[k]) >= 0 for k in causes), 'invalid stale breakdown')
        require(all(int(last[k]) > int(first[k]) >= 0 for k in ('inline_path','inline_obstacle')),
                'inactive inline planning')
    for key in ('submitted','completed','applied','stale','rejected','predictions','batches'):
        require(int(last[key])-int(first[key]) >= sum(m[key] for m in window['minutes']),
                'inconsistent totals for '+key)
    summary = summarize(window)
    return dict(label=run['label'], version=run['version'], jar_sha256=run['jar_sha256'],
                short_ms=times, **summary)


def pair(base, candidate):
    require(base['jar_sha256'] == BASE and base['version'] == '0.9.0', 'wrong baseline')
    require(candidate['jar_sha256'] != BASE and candidate['version'] in CANDIDATES, 'wrong candidate')
    for run in (base, candidate):
        require(all(run['steady'][key].get('cow_collision','off') == 'off'
                    for key in ('initial_stats','final_stats')), 'cow-only experiment is not a default run')
    old, new = audit(base), audit(candidate)
    errors = list(new['failures'])
    comparison = scale_compare.compare(base, candidate)
    for field in ('short_ms', 'ms'):
        for k, value in new[field].items():
            if Fraction(str(value))*10 > Fraction(str(old[field][k]))*11:
                errors.append(f'{field} {k} > +10%')
    for i, (a,b) in enumerate(zip([*base['runs'],base['realtime'],*base['steady']['minutes']],
                                  [*candidate['runs'],candidate['realtime'],*candidate['steady']['minutes']])):
        first, second = ((a,b) if 'worker_delta' in a else
                         (dict(worker_delta=a), dict(worker_delta=b)))
        for name, x, y in zip(('stale','rejected'), scale_compare.counters(first), scale_compare.counters(second)):
            if y-x > 2:
                errors.append(f'window {i+1} {name} > +2pp')
    return dict(base=old, candidate=new, comparison=comparison, failures=errors)


def gate(reports):
    require(len(reports) == 6, 'expected three baseline/candidate pairs')
    require(len({(r['jar_sha256'], r['version']) for r in reports[1::2]}) == 1, 'candidate changed')
    require(len({r['label'] for r in reports}) == 6 and
            len({r['steady']['end_ns'][0] for r in reports}) == 6, 'reused trial')
    require(all(a['steady']['end_ns'][-1] < b['steady']['end_ns'][0]
                for a,b in zip(reports, reports[1:])), 'overlap or out-of-order runs')
    for key in ('probe_sha256', 'probe_sources'):
        require(all(r[key] == reports[0][key] for r in reports), 'changed '+key)
    for group in (reports[::2], reports[1::2]):
        require(len({r['wrapped_jar_sha256'] for r in group}) == 1, 'wrapped JAR changed')
    pairs = [pair(a,b) for a,b in zip(reports[::2], reports[1::2])]
    return dict(performance_pass=all(not p['failures'] for p in pairs), pairs=pairs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs='+', help='one diagnostic run or three alternating pairs')
    args = parser.parse_args()
    reports = [read(p) for p in args.reports]
    result = audit(reports[0]) if len(reports) == 1 else gate(reports)
    print(json.dumps(result, indent=2, allow_nan=False))
    if not result.get('performance_pass', not result.get('failures')):
        raise SystemExit(1)
