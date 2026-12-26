from itertools import islice
import json
from pathlib import Path
import unittest

from tools import scale_test, social_cost


def fixture(mode):
    path = Path(__file__).resolve().parents[1]/'docs/benchmarks/v071/benchmark-v071.json'
    report = json.loads(path.read_text())
    report.update(social_cost.PLAN, social=mode, label=mode)
    report.pop('spatial', None)
    for run in [*report['runs'], report['realtime']]:
        windows = [run['final_stats']] if 'final_stats' in run else [s['stats'] for s in run['samples']]
        for i, stats in enumerate([run['initial_stats'], *windows]):
            stats.update(social=mode, social_observations=str(i*20 if mode != 'off' else 0),
                         social_bonds=str(i if mode != 'off' else 0), social_alarms='0')
    return report


class CostTest(unittest.TestCase):
    def setUp(self):
        self.off, self.familiar, self.alarm = map(fixture, social_cost.MODES)

    def test_species(self):
        for cmds, cows in ((scale_test.summons(), 500), (scale_test.summons(True), 1000)):
            self.assertEqual(sum(cmd.startswith('summon cow ') for cmd in islice(cmds, 1000)), cows)

    def test_gate(self):
        for arm, ms in ((self.off, 10), (self.familiar, 11), (self.alarm, 11.0001)):
            for sample in arm['runs'][0]['samples']:
                sample['mspt'] = ms
        self.alarm['realtime']['query'] = ['P95: 1000ms P99: 2000ms. Sample: 100']
        out = social_cost.compare(self.off, self.familiar, self.alarm)['modes']
        self.assertTrue(out['familiar']['vs_off']['cost_pass'])
        self.assertEqual(out['alarm']['vs_off']['over_10_percent'], ['100', 'P95', 'P99'])
        self.assertEqual(out['alarm']['windows']['live']['social_observations'], 20)

    def test_controls(self):
        for key, value in [('jar_sha256', '7'*64), ('model_sha256', '0'*64), ('scene', 'mixed'),
                           ('version', '0.8.4'), ('social','alarm'), ('realtime_seconds', 5)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                social_cost.compare(self.off, dict(self.familiar, **{key:value}), self.alarm)

    def test_runtime(self):
        last = self.alarm['realtime']['final_stats']
        for key, value in [('social', 'off'), ('social_observations', '0'), ('failures', '1'),
                           ('actors', '900'), ('model', 'new/planner'), ('workers', '0')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                social_cost.workload(dict(self.alarm['realtime'], final_stats=dict(last, **{key:value})),
                                     'alarm', last['model'])
        self.off['runs'][1]['worker_delta']['stale'] += 1
        with self.assertRaises(ValueError):
            social_cost.compare(self.off, self.familiar, self.alarm)
