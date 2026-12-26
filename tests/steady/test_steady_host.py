import unittest
from tools.steady_host import summarize

NS = 1_000_000_000


class TestHostSample(unittest.TestCase):
    def test_buckets_wrap_and_ignore_offset(self):
        rows = [(i*NS, (i+5)*NS, i*100, i*75) for i in range(47, 228)]
        groups = summarize(rows)
        self.assertEqual([r['samples'] for r in groups], [60, 60, 60])
        self.assertEqual([r['mean_busy_pct'] for r in groups], [25, 25, 25])

    def test_missing_seconds_and_invalid_counter_or_clock(self):
        with self.assertRaises(ValueError):
            summarize([(0, 0, 0, 0), (NS, NS, 100, 25)])
        for next_row in [(NS,NS,100,101), (NS,NS,0,0), (NS,NS*2,100,25), (2*NS,NS,100,25)]:
            with self.assertRaisesRegex(ValueError, 'invalid clock or CPU'):
                summarize([(0,0,0,0),next_row])
