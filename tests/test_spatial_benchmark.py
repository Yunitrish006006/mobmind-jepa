import unittest

from tools.spatial_benchmark import ORDER, comparison, measurement


def stats(mode, factor):
    values = dict(spatial=mode, profile='AUTO', workers='1', failures='0',
                  predictions=200 * factor, spatial_queries=100 * factor,
                  worker_cpu_ms=32 * factor, submitted=200 * factor, completed=198 * factor,
                  applied=194 * factor, stale=4 * factor, batches=7 * factor, rejected=0,
                  spatial_cpu_ns=10_000 * factor, spatial_alloc_bytes=20_000 * factor)
    if mode == 'on':
        values.update(section_hits=370 * factor, section_misses=88 * factor,
                      section_bypass=3 * factor, section_grows=0,
                      spatial_mismatch=0, spatial_fallback=0)
    return {key: str(value) for key, value in values.items()}


class SpatialBenchmarkTest(unittest.TestCase):
    def test_window_deltas_and_normalization(self):
        off = measurement('off', stats('off', 2), stats('off', 3), 0, 161, 160, 20.0)
        before, after = stats('on', 8), stats('on', 9)
        before.update(section_grows='8', spatial_mismatch='1', spatial_fallback='2')
        after.update(section_grows='9', spatial_mismatch='1', spatial_fallback='2')
        on = measurement('on', before, after, 161, 322, 160, 18.0)
        self.assertEqual(off['elapsed_ticks'], 161)
        self.assertEqual(off['predictions_per_tick'], 200 / 161)
        self.assertEqual(off['spatial_delta'], dict(spatial_queries=100, spatial_cpu_ns=10_000,
                                                   spatial_alloc_bytes=20_000))
        self.assertEqual(off['spatial_cpu_ns_per_query'], 100)
        self.assertEqual(off['spatial_alloc_bytes_per_query'], 200)
        self.assertEqual(on['spatial_delta']['section_hits'], 370)
        self.assertEqual(on['spatial_delta']['section_misses'], 88)
        self.assertEqual(on['spatial_delta']['section_bypass'], 3)
        self.assertEqual(on['spatial_delta']['section_grows'], 1)
        self.assertEqual(on['spatial_delta']['spatial_mismatch'], 0)
        self.assertEqual(on['spatial_delta']['spatial_fallback'], 0)
        self.assertEqual(on['worker_delta']['applied'], 194)

    def test_reject_invalid_windows(self):
        before, after = stats('on', 1), stats('on', 2)
        for key, value in [('spatial', 'disabled'), ('failures', '1'), ('predictions', '200'),
                           ('spatial_queries', '100'), ('section_hits', '370'),
                           ('section_misses', '88'), ('section_bypass', '2'),
                           ('spatial_mismatch', '1'), ('spatial_fallback', '1'),
                           ('spatial_cpu_ns', '-1'), ('spatial_alloc_bytes', '19999')]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                measurement('on', before, dict(after, **{key: value}), 0, 160, 160, 10)
        with self.assertRaises(RuntimeError):
            measurement('on', before, dict(after, applied=before['applied']), 0, 160, 160, 10)
        for end, mspt in [(159, 10), (160, 0), (160, float('nan'))]:
            with self.subTest(end=end, mspt=mspt), self.assertRaises(ValueError):
                measurement('on', before, after, 0, end, 160, mspt)

    def windows(self, timings):
        windows = []
        for i, (mode, timing) in enumerate(zip(ORDER, timings)):
            before, after = stats(mode, 1), stats(mode, 2)
            before['spatial_alloc_bytes'] = after['spatial_alloc_bytes'] = '-1'
            windows.append(measurement(mode, before, after, i * 160, (i + 1) * 160, 160, timing))
        return windows

    def test_abba_direction_balancing_and_symmetry(self):
        windows = self.windows((10, 16, 32, 80))
        result = comparison(windows)
        self.assertEqual(result['mspt']['on_over_off'], [1.6, 0.4])
        self.assertAlmostEqual(result['mspt']['geometric_on_over_off'], 0.8)
        self.assertAlmostEqual(result['mspt']['symmetric_change_percent'], -200 / 9)
        reverse = comparison(self.windows((16, 10, 80, 32)))
        self.assertAlmostEqual(reverse['mspt']['symmetric_change_percent'], 200 / 9)
        self.assertEqual(result['predictions_per_tick']['geometric_on_over_off'], 1)
        self.assertEqual(result['spatial_cpu_ns_per_query']['geometric_on_over_off'], 1)
        self.assertIsNone(result['spatial_alloc_bytes_per_query'])

    def test_reject_invalid_comparisons(self):
        windows = self.windows((10, 16, 32, 80))
        with self.assertRaises(ValueError):
            comparison(windows[:-1])
        with self.assertRaises(ValueError):
            comparison(windows[::-1][:2] + windows[:2])
        with self.assertRaises(ValueError):
            comparison(windows[:3] + [dict(windows[3], start_tick=481)])
        with self.assertRaises(ValueError):
            comparison(windows[:3] + [dict(windows[3], spatial_alloc_bytes_per_query=2)])
