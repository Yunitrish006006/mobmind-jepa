import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import torch

from training import species as experiment
from tools import species_dataset as dataset


def synthetic_export(folder, active_sha):
    codes = list(experiment.SOURCES)
    manifest = dict(reserved=dataset.RESERVED, minimum=dataset.MINIMUM, splits={})
    for split, seed in dataset.SEEDS.items():
        (folder / split).mkdir()
        sessions = []
        manifest['splits'][split] = dict(plan=dataset.protocol(split), sessions=sessions,
                                         hashes={'jepa/active.bin': active_sha})
        for scene in dataset.SCENES:
            records = np.zeros((10, len(codes)), dtype=experiment.ROW)
            records['seed'] = seed
            records['player'] = codes
            v = records['values']
            for i in (0, 144):
                v[:, :, i+1:i+120:8] = 1
                v[:, :, i+120] = codes
                v[:, :, i+123] = 1
            v[:, :, 128] = 1
            if scene.endswith('damage'):
                v[::2, :, 144+123] = .9
                v[1::2, :, 123] = .9
            path = folder / split / (scene + '.jep')
            path.write_bytes(b'JEP2' + records.tobytes())
            sessions.append(dataset.recording(path, seed, scene))
    (folder / 'manifest.json').write_text(json.dumps(manifest))
    return manifest


class SpeciesTests(unittest.TestCase):
    def test_exact_adjacency(self):
        rows = torch.zeros(7, 272)
        rows[:, 128] = torch.arange(7)
        rows[3, 127] = 1e-9
        self.assertEqual(experiment.windows(rows, 3)[:, :, 128].tolist(),
                         [[0, 1, 2], [3, 4, 5], [4, 5, 6]])
        self.assertEqual(len(experiment.windows(rows[:2], 3)), 0)
        self.assertEqual(len(experiment.windows(rows, 1)), 7)

    def test_open_loop_terminal_labels_and_downgrade(self):
        class Good:
            def __init__(self):
                self.head = torch.zeros(2, 33)
                self.head[1, 0] = 1

            def encoder(self, x):
                return x[:, :32]

            def predictor(self, za):
                z = za[:, :32].clone()
                z[:, 0] += za[:, 32]
                return z

        net = Good()
        sequences = torch.zeros(10, 3, 272)
        sequences[:, 1:, 0] = 1
        sequences[:, :, 128] = .25
        sequences[:, :, 123] = 1
        sequences[:5, -1, 144+123] = 1
        sequences[:, -1, 144+56] = .75
        result = experiment.compare(sequences, net, net, (0., 0.))
        self.assertEqual(result['candidate'], dict(brier=.25, front_mae_blocks=0.))
        self.assertEqual(result['damage_events'], 5)
        self.assertTrue(result['passed'])
        self.assertFalse(experiment.compare(sequences, net, net, (.5, 0.))['passed'])
        worse = Good()
        worse.head[1, 0] = .9
        self.assertFalse(experiment.compare(sequences, net, worse, (0., 0.))['passed'])
        for short in (sequences[:0], sequences[:9], sequences[1:]):
            result = experiment.compare(short, net, net, (0., 0.))
            self.assertFalse(result['sufficient'])
            self.assertFalse(result['passed'])

    def test_export_and_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            active = root / 'active.bin'
            net = experiment.JEPA()
            net.head = torch.zeros(2, 33)
            active.write_bytes(net.binary(123))
            digest = dataset.sha(active)
            manifest = synthetic_export(root, digest)
            info = manifest['splits']['train']
            series = experiment.load_split(root, 'train', info, digest)
            self.assertEqual(len(series), 24)
            self.assertEqual(series['slime', 'flat-control'][:, 120].tolist(), [5] * 10)
            out = root / 'build'
            with patch.multiple(experiment, ROOT=root, ACTIVE=active, EPOCHS=1,
                                REFERENCE=root / 'manifest.json'), redirect_stdout(io.StringIO()):
                with self.assertRaises(ValueError):
                    experiment.run(root, root / 'server')
                experiment.run(root, out)
                with self.assertRaises(FileExistsError):
                    experiment.run(root, out)
            report = json.loads((out / 'report.json').read_text())
            self.assertFalse(report['approved'])
            self.assertFalse(report['offline_passed'])
            self.assertEqual(dataset.sha(active), digest)
            self.assertEqual(dataset.sha(out / 'candidate.bin'), report['candidate_sha256'])
            model, version = experiment.JEPA.read(out / 'candidate.bin')
            self.assertIsNotNone(model.head)
            self.assertEqual(version, report['version'])
            self.assertEqual((out / 'candidate.parity').stat().st_size, 240 * 178 * 4)
            self.assertEqual(report['overlap']['train_test']['transition'], 240)
            for group in ('valid', 'test'):
                cells = report[group]['cells']
                self.assertEqual(len(cells), 36)
                for cell in cells:
                    self.assertEqual(cell['n'], 2 * (11 - cell['steps']))
                    self.assertEqual(cell['sufficient'], cell['steps'] == 1)
            with self.assertRaises(ValueError):
                experiment.load_split(root, 'valid', info, digest)
            with self.assertRaises(ValueError):
                experiment.load_split(root, 'train', info, 'wrong-model')
            path = root / 'train/flat-control.jep'
            raw = bytearray(path.read_bytes())
            raw[13:17] = np.array([.25], dtype='>f4').tobytes()
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'manifest mismatch'):
                experiment.load_split(root, 'train', info, digest)
            raw[5:13] = dataset.RESERVED.to_bytes(8, 'big')
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'expected seed'):
                experiment.load_split(root, 'train', info, digest)


if __name__ == '__main__':
    unittest.main()
