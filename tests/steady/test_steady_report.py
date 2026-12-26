"""Exercise the steady gate with deterministic synthetic windows, never a live JVM."""
from bisect import bisect_left
import json
from pathlib import Path
import re
import struct
import unittest
from uuid import UUID

from tools import scale_test, steady_report as report


FIXTURE = Path(__file__).resolve().parents[2] / 'docs/benchmarks/v090/benchmark-off090.json'
MS = 1_000_000
SECOND = 1000 * MS


def summoned_uuid(command):
    words = re.search(r'UUID:\[I;([0-9,]+)\]', command)[1]
    return str(UUID(bytes=struct.pack('>4i', *map(int, words.split(',')))))


IDS = [summoned_uuid(cmd) for cmd in scale_test.summons(cows_only=True)][:1000]


def trace(offset=0):
    n = 12_000
    times = [offset+i*50*MS for i in range(n+1)]
    minutes = [dict(start=i, end=i+1200, decisions=[30]*1000, max_wait=[0]*1000,
                    max_gap=[40]*1000, submitted=30_000, completed=30_000,
                    applied=30_000, predictions=30_000, stale=0, rejected=0,
                    failures=0, batches=4000, normal=30_000, priority=0,
                    deferred=0, inflight=25, pending_ai=0) for i in range(0, n, 1200)]
    return dict(seconds=600, tick=list(range(77, 77+n+1)), game_time=list(range(100, 100+n+1)),
                ids=IDS.copy(), minutes=minutes, end_ns=times,
                full_ns=[21*MS]*(n+1), vanilla_ns=[20*MS]*(n+1), probe_ns=[10_000]*(n+1),
                gc_count=3, gc_ms=13, sched_before=[0, 0],
                sched_after=[n*10*MS, n*MS])


def run(index):
    data = json.loads(FIXTURE.read_text())
    if index % 2:
        data.update(version='0.9.1', jar_sha256='a'*64)
    window = trace((index+1)*1000*SECOND)
    initial = data['realtime']['final_stats'].copy()
    final = initial.copy()
    for key in ('submitted', 'completed', 'applied', 'predictions', 'batches', 'normal'):
        final[key] = str(int(initial[key]) + sum(m[key] for m in window['minutes']))
    window.update(initial_stats=initial, final_stats=final)
    data.update(label=f'trial-{index}', steady_seconds=600, steady=window, probe_sha256='c'*64,
                wrapped_jar_sha256=('d' if index % 2 else 'e')*64,
                probe_sources={'SteadyProbe.java': 'f'*64, 'SteadyStart.java': 'b'*64})
    if index % 2:
        snapshots = []
        for stage in data['runs']:
            snapshots.append(stage['initial_stats'])
            snapshots.extend(s['stats'] for s in stage['samples'])
        for stage in (data['realtime'], window):
            snapshots.extend([stage['initial_stats'], stage['final_stats']])
        for count, stats in enumerate(snapshots):
            stats.update(spatial='auto', spatial_indexed=str(count*100),
                         spatial_mismatch='0', spatial_fallback='0')
    return data


class TestSliding(unittest.TestCase):
    def test_minimum_inside_stall_between_completions(self):
        # (1, 6] is empty. Looking only at completion endpoints misses it.
        self.assertEqual(report.minimum_ticks([0, 1, 7, 8], 5), 0)
        self.assertEqual(report.minimum_ticks([0, 1, 6, 7], 5), 1)
        self.assertEqual(report.minimum_ticks([0, 2, 4, 6, 8], 4), 2)
        with self.assertRaises(ValueError):
            report.minimum_ticks([0, 2, 3], 4)

    def test_stall_straddles_minutes_even_when_aligned_counts_pass(self):
        data = trace()
        times = data['end_ns']
        # Lose 40 completions over two seconds centred at the minute boundary.
        # Recover at 25 TPS afterward, preserving the overall average.
        times[1180:1380] = [61*SECOND + i*40*MS for i in range(200)]
        for i, m in enumerate(data['minutes']):
            m['start'] = bisect_left(times, i*60*SECOND)
            m['end'] = bisect_left(times, (i+1)*60*SECOND)
            self.assertGreaterEqual(m['end']-m['start'], 1170)
        summary = report.summarize(data)
        self.assertEqual(summary['tps'], 20)
        self.assertLess(summary['min_60s_tps'], 19.5)
        self.assertIn('sliding TPS', summary['failures'])

    def test_nearest_rank_and_exclusion_of_baseline(self):
        self.assertEqual(report.tails([i*MS for i in range(100, 0, -1)]), dict(P95=95, P99=99))
        self.assertEqual(report.tails([i*MS for i in range(1, 102)]), dict(P95=96, P99=100))
        data = trace()
        data['full_ns'] = [999*MS]+[21*MS]*11400+[38*MS]*480+[49*MS]*120
        self.assertEqual(report.summarize(data)['ms'], dict(P95=21, P99=38))


class TestAudit(unittest.TestCase):
    def test_missing_or_corrupt_data(self):
        for key in ('full_ns', 'vanilla_ns', 'probe_ns', 'tick', 'game_time', 'end_ns', 'minutes', 'ids'):
            data = trace()
            data[key].pop()
            with self.subTest(key=key), self.assertRaises(ValueError):
                report.summarize(data)
        for key in ('max_gap', 'max_wait', 'decisions'):
            data = trace()
            data['minutes'][4][key].pop()
            with self.subTest(key=key), self.assertRaises(ValueError):
                report.summarize(data)

    def test_substitution_and_duplicate_uuid(self):
        for value in (IDS[0], str(UUID(int=1))):
            data = trace()
            data['ids'][-1] = value
            with self.assertRaises(ValueError):
                report.summarize(data)

    def test_wrong_minute_or_end_boundary(self):
        for change in (-1, 1):
            data = trace()
            data['minutes'][1]['end'] += change
            data['minutes'][2]['start'] += change
            with self.assertRaises(ValueError):
                report.summarize(data)
        data = trace()
        data['end_ns'][-1] -= 1
        with self.assertRaises(ValueError):
            report.summarize(data)

    def test_any_failed_round_blocks_release(self):
        reports = [run(i) for i in range(6)]
        self.assertTrue(report.gate(reports)['performance_pass'])
        # At exactly +10% the unrounded cost passes. One nanosecond more
        # in the second candidate alone must fail the aggregate decision.
        full = reports[3]['steady']['full_ns']
        full[1:] = [23_100_000]*12000
        self.assertTrue(report.gate(reports)['performance_pass'])
        full[-121:] = [23_100_001]*121
        result = report.gate(reports)
        self.assertFalse(result['performance_pass'])
        self.assertEqual([bool(pair['failures']) for pair in result['pairs']], [False, True, False])

    def test_inconsistent_counters_or_truncated_timing(self):
        data = trace()
        data['minutes'][0]['normal'] += 1
        with self.assertRaises(ValueError):
            report.summarize(data)
        data = trace()
        data['full_ns'][1] = data['vanilla_ns'][1]-1
        with self.assertRaises(ValueError):
            report.summarize(data)

    def test_new_candidate_keeps_same_gate(self):
        reports = [run(i) for i in range(6)]
        for candidate in reports[1::2]:
            candidate['version'] = '0.9.2'
            candidate['steady']['initial_stats']['floor_section_scans'] = '15'
            candidate['steady']['final_stats']['floor_section_scans'] = '150'
        self.assertTrue(report.gate(reports)['performance_pass'])
        reports[1]['steady']['final_stats']['floor_section_scans'] = '15'
        with self.assertRaisesRegex(ValueError, 'inactive section reads'):
            report.gate(reports)
        reports[1]['steady']['final_stats']['floor_section_scans'] = '150'
        reports[1]['version'] = '0.9.1'
        with self.assertRaisesRegex(ValueError, 'candidate changed'):
            report.gate(reports)
        reports[1]['version'] = '0.9.2'
        reports[1]['steady']['initial_stats']['cow_collision'] = 'on'
        with self.assertRaisesRegex(ValueError, 'cow-only'):
            report.gate(reports)

    def test_navigation_candidate_accounts_for_all_expired_or_cancelled_results(self):
        r = run(1)
        r['version'] = '0.9.3'
        for i, key in enumerate(('initial_stats', 'final_stats')):
            stats = r['steady'][key]
            stats.update(dict.fromkeys(('stale_'+s for s in report.STALE_REASONS), '0'))
            stats.update(stale_yaw=stats['stale'], inline_obstacle=str(i), inline_path=str(i),
                         floor_section_scans=str(i))
        report.audit(r)
        stats['stale_collision'] = '1'
        with self.assertRaisesRegex(ValueError, 'unaccounted stale'):
            report.audit(r)
        stats.update(stale_collision='0', inline_path='0')
        with self.assertRaisesRegex(ValueError, 'inactive inline'):
            report.audit(r)

    def test_individual_actor_starvation(self):
        for key, value in [('max_wait', 22), ('max_gap', 62), ('decisions', 0)]:
            data = trace()
            data['minutes'][8][key][999] = value
            if key == 'decisions':
                data['minutes'][8]['normal'] -= 30
            with self.subTest(key=key):
                self.assertTrue(report.summarize(data)['failures'])

    def test_worker_rate_limits_use_each_minute(self):
        baseline = run(0)
        for key, allowed in [('stale', 600), ('rejected', 612)]:
            # 600/30000 is exactly 2%. Rejections are divided by all
            # attempts, so 612/30612 passes and 613/30613 fails.
            candidate = run(1)
            w = candidate['steady']
            m = w['minutes'][9]
            for delta in (allowed, 1):
                m[key] += delta
                stats = w['final_stats']
                stats[key] = str(int(stats[key])+delta)
                if key == 'stale':
                    m['applied'] -= delta
                    stats['applied'] = str(int(stats['applied'])-delta)
                with self.subTest(key=key, count=m[key]):
                    pair = report.pair(baseline, candidate)
                    self.assertEqual(bool(pair['failures']), delta == 1)

    def test_mismatched_probe_digest(self):
        reports = [run(i) for i in range(6)]
        reports[4]['probe_sha256'] = '1'*64
        with self.assertRaises(ValueError):
            report.gate(reports)

    def test_changed_model_in_steady_window(self):
        candidate = run(1)
        candidate['steady']['final_stats']['model'] = '42/planner'
        with self.assertRaises(ValueError):
            report.audit(candidate)

    def test_missing_or_reused_round(self):
        reports = [run(i) for i in range(6)]
        with self.assertRaises(ValueError):
            report.gate(reports[:4])
        reports[5] = dict(reports[1], label='relabeled')
        with self.assertRaises(ValueError):
            report.gate(reports)


if __name__ == '__main__':
    unittest.main()
