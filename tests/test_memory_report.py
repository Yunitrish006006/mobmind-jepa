from contextlib import redirect_stdout
from io import StringIO
import unittest

from tools.memory_benchmark import CLEARED_PROTOCOL, probe_outcome
from tools.memory_report import MODES, SCENARIOS, combine, summarize


def report(seed):
    rows = []
    for scenario in SCENARIOS:
        for mode in MODES:
            row = dict(seed=seed, mode=mode, scenario=scenario, uuid=str(seed), outcome='timeout')
            if scenario == 'moved':
                row['return_trip'] = dict(outcome='ineligible')
            rows.append(row)
    return dict(seeds=[seed], modes=MODES, trials=rows, jar_sha256='jar', model_sha256='model')


def isolated_report(seed=1):
    data = dict(report(seed), wolf_hunger=0, limit=300, cleared_protocol=CLEARED_PROTOCOL)
    for row in data['trials']:
        wolf = row['scenario'] == 'wolf'
        row.update(start_hunger=0 if wolf else 100, start_fatigue=0, zone_entries=0,
                   sample_interval=2 if wolf else 5, elapsed=2 if wolf else 300)
        if row['scenario'] != 'hazard':
            continue
        mode = row['mode']
        before = int(mode != 'off')
        wait = dict(ticks=2420, outside=True, damage=1, places=before,
                    learned_hurts=before, safe_visits=0, eat_ticks=0)
        row.update(hazard_wait=wait, start_places=before, repeat_hurt=False)
        row['cleared_probe'] = dict(
            uuid=f'probe-{seed}', wait=wait.copy(), start_hunger=0, start_fatigue=100,
            before=before, after=int(mode == 'places'), safe_visits=int(mode == 'adaptive'),
            center_ticks=25, exit_ticks=60, at_center=True, outside=True,
            center_decisions=2, exit_decisions=3, during_wait=0, damage=1, eat_ticks=0,
            outcome='pass')
    return data


def hazard(data, mode='adaptive'):
    return next(r for r in data['trials'] if r['scenario'] == 'hazard' and r['mode'] == mode)


class MemoryReportTest(unittest.TestCase):
    def test_complete_pairs(self):
        data = combine([report(2), report(1)])
        self.assertEqual(data['seeds'], [1, 2])
        self.assertEqual(len(data['trials']), 2 * len(MODES) * len(SCENARIOS))

    def test_no_mixed_inputs(self):
        for key in ('jar_sha256', 'model_sha256'):
            with self.assertRaises(ValueError):
                combine([report(1), dict(report(2), **{key: 'different'})])
        with self.assertRaises(ValueError):
            combine([report(1), report(1)])

    def test_missing_and_unpaired_rows(self):
        data = report(1)
        data['trials'][0]['uuid'] = 'another'
        with self.assertRaises(ValueError):
            combine([data])
        data['trials'].pop(0)
        with self.assertRaises(ValueError):
            combine([data])

    def test_isolated_threat(self):
        data = dict(report(1), wolf_hunger=0)
        for row in data['trials']:
            row.update(start_hunger=0 if row['scenario']=='wolf' else 100,
                       start_fatigue=0, sample_interval=2, elapsed=2)
        combine([data])
        next(row for row in data['trials'] if row['scenario']=='wolf')['start_hunger']=100
        with self.assertRaises(ValueError):
            combine([data])

    def test_isolated_probe_requires_both_controls(self):
        for mode, change in [('off', dict(safe_visits=1)), ('places', dict(after=0)),
                             ('adaptive', dict(safe_visits=0)), ('adaptive', dict(after=1))]:
            with self.subTest(mode=mode, change=change):
                data = isolated_report()
                probe = hazard(data, mode)['cleared_probe']
                probe.update(change)
                self.assertEqual(probe_outcome(probe, mode), 'fail')
                with self.assertRaises(ValueError):
                    combine([data])  # stale pass label
                probe['outcome'] = 'fail'
                output = StringIO()
                with redirect_stdout(output):
                    summarize(combine([data, isolated_report(2)]))
                self.assertIn('including controls 1 / 2 passed [2]', output.getvalue())

    def test_uncontrolled_probes_stay_in_denominator(self):
        for change in [dict(during_wait=1), dict(start_hunger=100), dict(start_fatigue=0),
                       dict(at_center=False), dict(outside=False), dict(damage=2),
                       dict(eat_ticks=1), dict(before=0), dict(center_ticks=26),
                       dict(exit_ticks=59), dict(center_decisions=0), dict(exit_decisions=0),
                       dict(death=True)]:
            with self.subTest(change=change):
                data = isolated_report()
                probe = hazard(data)['cleared_probe']
                probe.update(change)
                self.assertEqual(probe_outcome(probe, 'adaptive'), 'ineligible')
                probe['outcome'] = 'ineligible'
                self.assertEqual(len(combine([data])['trials']), len(MODES) * len(SCENARIOS))

    def test_wait_is_controlled_in_both_trials(self):
        for change in [dict(safe_visits=1), dict(ticks=2400), dict(outside=False),
                       dict(learned_hurts=0), dict(places=0)]:
            with self.subTest(change=change):
                data = isolated_report()
                row = hazard(data)
                row['hazard_wait'].update(change)
                with self.assertRaises(ValueError):
                    combine([data])
                probe = row['cleared_probe']
                probe['wait'].update(change)
                self.assertEqual(probe_outcome(probe, 'adaptive'), 'ineligible')

    def test_isolated_probes_require_independent_paired_cows(self):
        for identity in ('other', '1'):
            data = isolated_report()
            hazard(data)['cleared_probe']['uuid'] = identity
            with self.assertRaises(ValueError):
                combine([data])
        data = isolated_report()
        del hazard(data)['cleared_probe']
        with self.assertRaises(ValueError):
            combine([data])

    def test_legacy_probes_read_separately(self):
        legacy = isolated_report(2)
        del legacy['cleared_protocol']
        with self.assertRaises(ValueError):
            combine([legacy])
        for mode in MODES:
            row = hazard(legacy, mode)
            del row['hazard_wait']
            row['cleared_probe'] = dict(before=1, after=1, during_wait=1, safe_visits=0)
        combine([legacy])
        with self.assertRaises(ValueError):
            combine([isolated_report(), legacy])

    def test_return_requires_meal(self):
        data = report(1)
        moved = next(r for r in data['trials'] if r['scenario'] == 'moved')
        moved['return_trip']['outcome'] = 'meal'
        with self.assertRaises(ValueError):
            combine([data])
        moved['outcome'] = 'meal'
        combine([data])
