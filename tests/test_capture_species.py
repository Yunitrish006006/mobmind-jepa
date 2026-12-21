import math
import tempfile
import unittest
from pathlib import Path

from tools.capture_species import ROOT, ROW, SOURCES, distinct_seeds, identity, summarize, summon


def sample(source, seed=2701, damage=None):
    obs = [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0] * 15 + [0.0] * 8
    obs[123] = 1.0
    future = obs.copy()
    if damage == 'health':
        future[123] = 0.9
    if damage == 'hurt':
        future[127] = 1.0
    if damage == 'invalid':
        future[127] = math.nan
    if damage == 'ray':
        future[0] = -0.1
    return ROW.pack(source, seed, *obs, *([0.0] * 16), *future)


class CaptureSummaryTest(unittest.TestCase):
    def setUp(self):
        build = ROOT / 'build'
        build.mkdir(exist_ok=True)
        directory = self.enterContext(tempfile.TemporaryDirectory(dir=build))
        self.path = Path(directory) / 'fixture.jep'
        self.complete = b''.join(sample(source) for source in SOURCES)

    def verify(self, rows, header=b'JEP2'):
        self.path.write_bytes(header + rows)
        return summarize(self.path, expected_seed=2701)

    def test_counts_health_and_hurt_transitions(self):
        report = self.verify(self.complete + sample(2, damage='health') + sample(6, damage='hurt'))
        self.assertEqual(report['seed'], 2701)
        self.assertEqual(report['players'], 0)
        self.assertEqual(report['rows'], 8)
        self.assertEqual(report['sources']['cow'], dict(rows=2, damage_events=1))
        self.assertEqual(report['sources']['bat'], dict(rows=2, damage_events=1))
        self.assertEqual(report['sources']['villager'], dict(rows=1, damage_events=0))

    def test_rejects_invalid_rows(self):
        for row, message in [
            (b'\x00', 'truncated'),
            (sample(1), 'player'),
            (sample(7), 'unknown source 7'),
            (sample(0, seed=2702), 'expected seed 2701'),
            (sample(0, damage='invalid'), 'invalid value'),
            (sample(0, damage='ray'), 'invalid ray'),
        ]:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.verify(self.complete + row)

    def test_rejects_incomplete_species_and_legacy_header(self):
        with self.assertRaisesRegex(ValueError, 'missing sources bat'):
            self.verify(self.complete[:-ROW.size])
        with self.assertRaisesRegex(ValueError, 'expected JEP2 header'):
            self.verify(self.complete, header=b'JEP1')

    def test_distinct_seeds_and_fixed_identity(self):
        distinct_seeds([2701, 2702, 2703])
        with self.assertRaisesRegex(ValueError, 'distinct world seed'):
            distinct_seeds([2701, 2702, 2701])
        self.assertEqual(len({identity(species) for species in SOURCES.values()}), len(SOURCES))
        self.assertIn('UUID:[I;1246056498,16384,-2147090432,268435462]', summon('bat', 0, 192, 0, 0))
