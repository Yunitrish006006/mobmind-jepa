"""Check and summarize paired cow trials from one or more v0.7.1+ test servers."""
import argparse
import json
from pathlib import Path

if __package__:
    from .memory_benchmark import CLEARED_PROTOCOL, MODES, SCENARIOS, probe_outcome, valid_wait
else:
    from memory_benchmark import CLEARED_PROTOCOL, MODES, SCENARIOS, probe_outcome, valid_wait


def check_probes(seed, rows):
    identities = set()
    for mode in MODES:
        row = rows['hazard', mode]
        try:
            probe = row['cleared_probe']
            identities.add(probe['uuid'])
            if (not probe['uuid'] or probe['uuid'] == row['uuid']
                    or not valid_wait(row['hazard_wait'], mode)
                    or row['start_places'] != row['hazard_wait']['places']
                    or probe['outcome'] != probe_outcome(probe, mode)):
                raise ValueError(f'inconsistent hazard probe {seed} {mode}')
        except (KeyError, TypeError) as exc:
            raise ValueError(f'incomplete hazard probe {seed} {mode}') from exc
    if len(identities) != 1:
        raise ValueError(f'unpaired hazard probe {seed}')


def combine(reports):
    """Require disjoint worlds, identical test settings and complete paired rows."""
    common = None
    worlds = {}
    for report in reports:
        settings = {k: v for k, v in report.items() if k not in ('seeds', 'trials')}
        if not settings.get('jar_sha256') or not settings.get('model_sha256'):
            raise ValueError('missing build or model identity')
        if common is not None and settings != common:
            raise ValueError('different builds, models or test settings')
        common = settings
        if 'cleared_protocol' in settings and (
                settings['cleared_protocol'] != CLEARED_PROTOCOL or settings.get('wolf_hunger') != 0):
            raise ValueError('unknown or incomplete hazard protocol')
        if tuple(settings['modes']) != MODES:
            raise ValueError('comparison requires all memory modes')
        seeds = report['seeds']
        if len(set(seeds)) != len(seeds) or worlds.keys() & set(seeds):
            raise ValueError('duplicate seed')
        worlds.update({seed: {} for seed in seeds})
        for row in report['trials']:
            seed, key = row['seed'], (row['scenario'], row['mode'])
            if seed not in seeds or key in worlds[seed]:
                raise ValueError(f'unexpected or duplicate trial {seed} {key}')
            # Older reports used hungry cows even for the threat probe.
            # Never merge those controls with the isolated protocol.
            if 'wolf_hunger' in settings:
                wolf = row['scenario'] == 'wolf'
                expected_hunger = 0 if wolf else 100
                if (settings['wolf_hunger'] != 0 or row.get('start_hunger') != expected_hunger
                        or row.get('start_fatigue') != 0):
                    raise ValueError(f'uncontrolled needs {seed} {key}')
                if wolf and (row.get('sample_interval') != 2 or row.get('elapsed') != 2):
                    raise ValueError(f'missing first decision {seed} {key}')
            if 'hazard_wait' in row and 'cleared_protocol' not in settings:
                raise ValueError(f'missing hazard protocol {seed} {key}')
            if row['scenario'] == 'moved':
                trip = row['return_trip']
                eligible = row['outcome'] == 'meal'
                if eligible and 'wolf_hunger' in settings and (
                        trip.get('start_hunger') != 100 or trip.get('start_fatigue') != 0):
                    raise ValueError(f'uncontrolled return trip {seed} {key}')
                if eligible != (trip['outcome'] != 'ineligible'):
                    raise ValueError(f'inconsistent return trip {seed} {key}')
            worlds[seed][key] = row
    if not worlds:
        raise ValueError('no worlds')
    expected = {(s, m) for s in SCENARIOS for m in MODES}
    for seed, rows in worlds.items():
        if rows.keys() != expected:
            raise ValueError(f'incomplete scenario matrix for {seed}')
        for scenario in SCENARIOS:
            if len({rows[scenario, mode]['uuid'] for mode in MODES}) != 1:
                raise ValueError(f'unpaired cow for {seed} {scenario}')
        if 'cleared_protocol' in common:
            check_probes(seed, rows)
    return dict(common, seeds=sorted(worlds),
                trials=[r for seed in sorted(worlds) for r in worlds[seed].values()])


def summarize(data):
    rows = {(r['seed'], r['scenario'], r['mode']): r for r in data['trials']}
    seeds = data['seeds']
    for mode in MODES:
        print(mode)
        for scenario in SCENARIOS:
            trials = [rows[seed, scenario, mode] for seed in seeds]
            print(' ', scenario, [r['elapsed'] if r['outcome'] == 'meal' else r['outcome']
                                  for r in trials], 'zone entries', sum(r['zone_entries'] for r in trials))
            if scenario == 'moved':
                if all(r.get('actions') and 'rescan_rays' in r['actions'][-1] for r in trials):
                    # A visible miss can be confirmed before entering the old zone.
                    print('  misses', [r['misses'] for r in trials],
                          'extra rays', [r['actions'][-1]['rescan_rays'] for r in trials],
                          'rescan hits', [r['actions'][-1]['rescan_hits'] for r in trials])
                trips = [r['return_trip'] for r in trials]
                print('  both meals', sum(t['outcome'] == 'meal' for t in trips), '/', len(seeds),
                      'eligible', sum(t['outcome'] != 'ineligible' for t in trips))
            if scenario == 'hazard':
                print('  repeat injuries', sum(r['repeat_hurt'] for r in trials))
                if 'cleared_protocol' in data:
                    print('  cleared probe', [r['cleared_probe']['outcome'] for r in trials])
    if 'cleared_protocol' in data:
        # An adaptive change is interpretable only alongside both unchanged controls.
        passed = [seed for seed in seeds if all(
            rows[seed, 'hazard', mode]['cleared_probe']['outcome'] == 'pass' for mode in MODES)]
        print('cleared probe including controls', len(passed), '/', len(seeds), 'passed', passed)
    else:
        print('legacy hazard probe without isolated controls')
    for trip in (False, True):
        eligible, wins = [], []
        for seed in seeds:
            a, b = (rows[seed, 'moved', mode] for mode in ('places', 'adaptive'))
            if trip:
                a, b = a['return_trip'], b['return_trip']
                if 'ineligible' in (a['outcome'], b['outcome']):
                    continue
            eligible.append(seed)
            old = a['elapsed'] if a['outcome'] == 'meal' else data['limit']
            if b['outcome'] == 'meal' and (old - b['elapsed'] >= 20 or b['zone_entries'] < a['zone_entries']):
                wins.append(seed)
        print('return' if trip else 'moved', 'paired', eligible, 'adaptive faster or fewer visits', wins)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs='+', type=Path)
    parser.add_argument('--out', type=Path, help='save the combined trials')
    args = parser.parse_args()
    comparison = combine(json.loads(path.read_text()) for path in args.reports)
    summarize(comparison)
    if args.out:
        args.out.write_text(json.dumps(comparison, indent=2) + '\n')
