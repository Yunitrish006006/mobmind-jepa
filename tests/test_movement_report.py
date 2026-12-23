import unittest

from tools.movement_report import summarize


class MovementReportTest(unittest.TestCase):
    def setUp(self):
        self.windows = []
        for mode in ['off', 'on', 'on', 'off'] * 2:
            scale = 1_000_000 if mode == 'off' else 500_000
            ticks = dict(cpuNs=[scale]*110, bytes=[2*scale]*110,
                         wallNs=[x*scale for x in range(110, 0, -1)])
            self.windows.append(dict(mode=mode, ticks=ticks))

    def test_pair_order_and_nearest_rank(self):
        data = summarize(self.windows)
        self.assertEqual(data['cpu_ms'], dict(off=1, on=.5, change_percent=-50, lower_pairs=4))
        self.assertEqual(data['allocated_MB']['off'], 2)
        self.assertEqual(data['p95_ms']['off'], 105)
        self.assertEqual(data['p99_ms']['off'], 109)

    def test_reject_missing_ticks_or_unbalanced_pairs(self):
        with self.assertRaises(ValueError):
            summarize(self.windows[1:])
        self.windows[-1]['ticks']['wallNs'].pop()
        with self.assertRaises(ValueError):
            summarize(self.windows)
