"""Offline checks for tools/steady_test.py. No game installation is needed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from steady_test import validate


def trace(seconds=61):
    n = 20*seconds+1
    starts = range(0, n-1, 1200)
    return dict(seconds=seconds, ids=list(range(1000)), tick=list(range(55, 55+n)),
                game_time=list(range(80, 80+n)), end_ns=[100+i*50_000_000 for i in range(n)],
                vanilla_ns=[15_000_000]*n, full_ns=[15_001_000]*n, probe_ns=[5_000]*n,
                sched_before=[12, 3], sched_after=[12+(n-1)*12_000_000, 3+(n-1)*1_000_000],
                minutes=[dict(start=i, end=min(n-1, i+1200), decisions=[1]*1000,
                              max_wait=[3]*1000, max_gap=[24]*1000, failures=0,
                              applied=1000, predictions=1000) for i in starts])


class TestProbe(unittest.TestCase):
    def test_short_exact_partial_and_full_windows(self):
        for duration in (1, 60, 61, 600):
            data = trace(duration)
            validate(data)
            self.assertEqual(data['server_thread_scheduler'],
                             dict(cpu_ms_per_tick=12.0, runnable_wait_ms_per_tick=1.0))

    def test_crossing_deadline(self):
        data = trace(1)
        data['end_ns'][-1] += 7_000_000
        validate(data)
        data['end_ns'][-2] += 50_000_000
        with self.assertRaises(RuntimeError):
            validate(data)

    def test_gaps_duplicates_and_invalid_costs(self):
        for key in ('tick', 'game_time', 'end_ns', 'vanilla_ns', 'full_ns', 'probe_ns', 'ids'):
            data = trace()
            data[key][105] = 0
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                validate(data)

    def test_invalid_minute(self):
        for key, value in [('start', 1199), ('end', 1219), ('decisions', [1]*999),
                           ('max_wait', [-1]*1000), ('max_gap', []), ('failures', 1),
                           ('predictions', 0), ('applied', 0)]:
            data = trace()
            data['minutes'][1][key] = value
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                validate(data)
