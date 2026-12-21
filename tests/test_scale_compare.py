import copy
import json
from pathlib import Path
import unittest

from tools.scale_compare import compare
from tools.scale_test import check_spatial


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
