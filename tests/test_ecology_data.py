import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from training import ecology_data as data


SEED = -(2**48 + 7)


def sample(code, seed=SEED, edits=None):
    obs = [1., 1.] + [0.] * 6
    obs = obs * 15 + [.05, -.08, 0., 1., 1., 0., 0., 0.]
    if code == 10:
        obs[120:122] = [0., .12]
        obs[124] = 0.
    values = obs + [0.] * 15 + [1.] + obs
    for i, value in (edits or {}).items():
        values[i] = value
    return struct.pack('>Bq272f', code, seed, *values)


COMPLETE = sample(7) + sample(8) + sample(10)


class EcologyDataTest(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=root))
        self.path = Path(folder) / 'capture.jep'

    def test_interleaving_damage_and_continuity(self):
        self.path.write_bytes(b'JEP2' + COMPLETE
                              + sample(7, edits={144 + 123: .9})
                              + sample(10, edits={144 + 127: 1.})
                              + sample(8, edits={122: -0.}) + COMPLETE)
        report = data.summarize(self.path, SEED)
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual((report['seed'], report['rows'], report['players']), (SEED, 9, 0))
        sources = report['sources']
        self.assertEqual(sources['sheep'], dict(rows=3, damage_events=1, motion_rows=3,
                                                gaps=1, runs=2, longest_run=2))
        self.assertEqual(sources['rabbit'], sources['sheep'])
        self.assertEqual(sources['pig']['damage_events'], 0)
        series = data.load(self.path)
        self.assertEqual(set(series), {'sheep', 'pig', 'rabbit'})
        # Signed zero is equal numerically but does not match byte for byte.
        self.assertEqual(list(map(len, series['pig'])), [1, 2])
        self.assertEqual(list(map(len, series['sheep'])), [2, 1])
        self.assertEqual(list(map(len, series['rabbit'])), [2, 1])
        run = series['sheep'][0]
        self.assertEqual(run.dtype, np.float32)
        self.assertEqual(run.shape, (2, 272))
        self.assertAlmostEqual(run[1, 144 + 123], .9)

    def test_rejects_incomplete_wrong_or_mixed_sessions(self):
        for raw, message in [
            (b'JEP1' + COMPLETE, 'JEP2'),
            (b'JEP2', 'sources'),
            (b'JEP2' + COMPLETE[:-1], 'truncated'),
            (b'JEP2' + sample(7) + sample(10), 'sources'),
            (b'JEP2' + COMPLETE + sample(1), 'player'),
            (b'JEP2' + COMPLETE + sample(2), 'sources'),
            (b'JEP2' + COMPLETE + sample(9), 'sources'),
            (b'JEP2' + COMPLETE + sample(8, seed=0), 'seed'),
        ]:
            self.path.write_bytes(raw)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                data.load(self.path)
        self.path.write_bytes(b'JEP2' + COMPLETE)
        with self.assertRaisesRegex(ValueError, 'seed'):
            data.summarize(self.path, SEED + 1)

    def test_rejects_corrupt_observations_and_actions(self):
        for edits in ({0: -.1}, {1: .5, 2: .5}, {1: 0.}, {144: 1.1}, {146: 1.},
                      {120: float('inf')}, {123: 1.1}, {124: .1}, {125: 2.}, {126: -1.2},
                      {144 + 127: -1.}, {128: float('nan')}, {143: 2.}):
            self.path.write_bytes(b'JEP2' + COMPLETE + sample(7, edits=edits))
            with self.subTest(edits=edits), self.assertRaisesRegex(ValueError, 'invalid'):
                data.summarize(self.path)

    def test_motion_requires_observation_even_when_jump_requested(self):
        for code, name in data.SOURCES.items():
            still = {120: 0., 144 + 120: 0., 124: 1., 144 + 124: 1., 132: 1.}
            rows = b''.join(sample(c, edits=still if c == code else {}) for c in data.SOURCES)
            self.path.write_bytes(b'JEP2' + rows)
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, 'movement for ' + name):
                data.load(self.path)

    def test_motion_at_future_endpoint_counts(self):
        self.path.write_bytes(b'JEP2' + sample(7) + sample(8)
                              + sample(10, edits={124: 1., 121: 0.}))
        report = data.summarize(self.path)
        self.assertEqual(report['sources']['rabbit']['motion_rows'], 1)
        self.assertEqual(report['sources']['rabbit']['gaps'], 0)
