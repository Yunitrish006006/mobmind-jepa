import unittest

from tools.memory_report import MODES, SCENARIOS, combine


def report(seed):
    rows = []
    for scenario in SCENARIOS:
        for mode in MODES:
            row = dict(seed=seed, mode=mode, scenario=scenario, uuid=str(seed), outcome='timeout')
            if scenario == 'moved':
                row['return_trip'] = dict(outcome='ineligible')
            rows.append(row)
    return dict(seeds=[seed], modes=MODES, trials=rows, jar_sha256='jar', model_sha256='model')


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

    def test_return_requires_meal(self):
        data = report(1)
        moved = next(r for r in data['trials'] if r['scenario'] == 'moved')
        moved['return_trip']['outcome'] = 'meal'
        with self.assertRaises(ValueError):
            combine([data])
        moved['outcome'] = 'meal'
        combine([data])
