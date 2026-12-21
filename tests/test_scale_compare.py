import copy
import json
from pathlib import Path
import unittest

from tools.scale_compare import compare


class ScaleComparisonTest(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / 'docs/benchmarks/v071/benchmark-v071.json'
        self.old = json.loads(source.read_text())
        self.new = copy.deepcopy(self.old)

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

    def test_missing_tail_or_failed_worker(self):
        self.new['realtime']['query'] = []
        with self.assertRaises(ValueError):
            compare(self.old, self.new)
        self.new = copy.deepcopy(self.old)
        self.new['runs'][1]['samples'][0]['stats']['failures'] = '1'
        with self.assertRaises(ValueError):
            compare(self.old, self.new)
