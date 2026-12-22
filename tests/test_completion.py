import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from completion_test import shortest, summarize


class CompletionTest(unittest.TestCase):
    def test_minimum_routes(self):
        self.assertEqual(shortest('flat', 14), 13)
        # Tangency to both inflated corners, then one block short of home.
        self.assertAlmostEqual(shortest('pillar', 14),
            math.hypot(.8, .95) + 1.9 + math.hypot(11.30, .95) - 1)
        self.assertAlmostEqual(shortest('maze', 14),
            math.hypot(1.8, 1.95) + 3*1.9 + 2*math.hypot(2.1, 3.9) + math.hypot(2.3, 1.95) - 1)

    def test_failures_count_toward_cost(self):
        miss = dict(cpu=2_000_000, arrival=0, near=50, firstReturn=2, closest=4, health=10)
        hit = dict(miss, cpu=1_000_000, arrival=100, path=16, arrivalGoal='EXPLORE')
        self.assertIsNone(summarize([miss], 13)['cpu_ms_per_success'])
        summary = summarize([hit, miss], 13)
        self.assertEqual(summary['cpu_ms_per_success'], 3)
        self.assertEqual(summary['goals'], {'EXPLORE': 1})
        self.assertEqual(summary['near'], 2)
        self.assertEqual(summary['arrived'], 1)
        self.assertAlmostEqual(summary['efficiency'], 13/16)
