import unittest
from tools.steady_phase import NS, bins


class ClockPhaseTest(unittest.TestCase):
    def test_midnight_exact_threshold_and_uncertain_second(self):
        timing = dict(end_ns=[0, NS, 2*NS, 21*NS, 22*NS],
                      full_ns=[80000000, 50000001, 50000000, 51000000, 60000000])
        clock = dict(request='23:59:58', done='00:00:20')
        rows = bins(timing, clock, 0)
        self.assertEqual(sum(r['ticks'] for r in rows), 4)
        self.assertEqual(sum(r['slow'] for r in rows), 3)
        self.assertEqual([rows[i]['slow'] for i in (11,0,3,4)], [1,0,1,1])
        shifted = bins(timing, clock, 1)
        self.assertEqual([shifted[i]['slow'] for i in (11,0,3,4)], [0,1,0,2])

    def test_reject_bad_alignment_and_clock_jumps(self):
        timing = dict(end_ns=[0,NS], full_ns=[1,2])
        clock = dict(request='14:01:10', done='14:01:11')
        with self.assertRaises(ValueError):
            bins(timing, dict(clock, done='14:03:11'), 0)
        with self.assertRaises(ValueError):
            bins(dict(timing, full_ns=[1]), clock, 0)
        with self.assertRaises(ValueError):
            bins(dict(timing, end_ns=[0,0]), clock, 0)
