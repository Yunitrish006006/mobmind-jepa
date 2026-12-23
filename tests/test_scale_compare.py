import copy
import json
from pathlib import Path
import unittest

from tools.scale_compare import compare
from tools.scale_test import check_spatial, scheduler_cost


class ScaleComparisonTest(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / 'docs/benchmarks/v071/benchmark-v071.json'
        self.old = json.loads(source.read_text())
        self.new = copy.deepcopy(self.old)

    def test_spatial_evidence(self):
        stats = dict(spatial='verify', spatial_queries='3', spatial_checked='3',
                     section_hits='1', spatial_mismatch='0', spatial_fallback='0')
        check_spatial(stats, 'verify')
        check_spatial(dict(stats, spatial='on', spatial_checked='0'), 'on')
        check_spatial({'spatial': 'off'}, 'off')
        for key, value in [('spatial', 'disabled'), ('section_hits', '0'), ('spatial_mismatch', '1'),
                           ('spatial_fallback', '1'), ('spatial_queries', '0'), ('spatial_checked', '2')]:
            with self.assertRaises(RuntimeError):
                check_spatial(dict(stats, **{key: value}), 'verify')

    def test_scheduler_cost(self):
        start=('10', 123, 90)
        self.assertEqual(scheduler_cost(start, ('10', 8_000_123, 4_000_090), 4),
                         dict(cpu_ms_per_tick=2, runnable_wait_ms_per_tick=1))
        for stop in (None, ('11', 999, 999), ('10', 10, 90), ('10', 150, 0)):
            self.assertIsNone(scheduler_cost(start, stop, 4))

    def test_deltas(self):
        for sample in self.new['runs'][0]['samples']:
            sample['mspt'] *= 0.75
        self.new['runs'][0]['worker_delta'].update(submitted=100, rejected=25, stale=3)
        result = compare(self.old, self.new)
        self.assertEqual(result['ms_change_percent']['100'], -25)
        self.assertEqual(result['ms_change_percent']['P99'], 0)
        self.assertEqual(result['rejected_change_pp']['100'], 20)
        self.assertEqual(result['stale_change_pp']['live'], 0)

    def test_mismatched_or_partial_runs(self):
        for field in ('model_sha256', 'memory', 'workers', 'seed', 'effective'):
            with self.assertRaises(ValueError):
                compare(self.old, dict(self.new, **{field: 'changed'}))
        self.new['runs'][1]['samples'].pop()
        with self.assertRaises(ValueError):
            compare(self.old, self.new)

    def test_memory_gate(self):
        self.old.update(version='0.6.1', memory=None)
        self.new.update(memory='adaptive')
        self.assertTrue(compare(self.old, self.new, memory_gate=True)['cost_pass'])
        self.old['runs'][0]['worker_delta'].update(submitted=1000, stale=73, rejected=0)
        self.new['runs'][0]['worker_delta'].update(submitted=1000, stale=93, rejected=0)
        self.assertTrue(compare(self.old, self.new, memory_gate=True)['cost_pass'])
        with self.assertRaises(ValueError):
            compare(self.old, self.new)
        for sample in self.new['runs'][1]['samples']:
            sample['mspt'] *= 1.10001
        self.new['runs'][0]['worker_delta'].update(submitted=100, rejected=25, stale=30)
        result = compare(self.old, self.new, memory_gate=True)
        self.assertEqual(result['over_10_percent'], ['300'])
        self.assertEqual(result['over_2_pp'], ['100/stale', '100/rejected'])
        self.assertFalse(result['cost_pass'])
        for key, value in [('memory', 'off'), ('profile', 'eco'), ('version', '0.7.8')]:
            with self.assertRaises(ValueError):
                compare(dict(self.old, **{key: value}), self.new, memory_gate=True)

    def test_missing_tail_or_failed_worker(self):
        self.new['realtime']['query'] = []
        with self.assertRaises(ValueError):
            compare(self.old, self.new)
        self.new = copy.deepcopy(self.old)
        self.new['runs'][1]['samples'][0]['stats']['failures'] = '1'
        with self.assertRaises(ValueError):
            compare(self.old, self.new)

    def test_model_gate_requires_rollback_and_exact_runtime_versions(self):
        original = self.old['model_sha256']
        self.new['model_sha256'] = 'different'
        trial = self.new['reload_trial'] = dict(original_sha256=original, restored_sha256=original,
            original='1797769274401/planner', candidate='2/planner', rolled_back=True, post_rollback_predictions=15)
        for stage in self.new['runs']:
            for sample in stage['samples']:
                sample['stats']['model'] = trial['candidate']
        self.new['realtime']['final_stats']['model'] = trial['candidate']
        self.assertTrue(compare(self.old, self.new, model_gate=True)['cost_pass'])
        for key, value in [('restored_sha256', 'other'), ('rolled_back',False),
                           ('post_rollback_predictions',0),('candidate',trial['original'])]:
            with self.assertRaises(ValueError):
                compare(self.old, dict(self.new,reload_trial=dict(trial,**{key:value})), model_gate=True)
        self.new['runs'][1]['samples'][0]['stats']['model'] = trial['original']
        with self.assertRaises(ValueError):
            compare(self.old, self.new, model_gate=True)
