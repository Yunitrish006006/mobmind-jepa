from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch

from training import multistep, species


class MultiStepTests(unittest.TestCase):
    def test_windows_preserve_actor_scene_and_gaps(self):
        series = {}
        for code, key in enumerate([('wolf', 'a'), ('wolf', 'b'), ('cow', 'b')]):
            rows = torch.zeros(8, 272)
            rows[:, 128] = 10 * code + torch.arange(8)
            series[key] = rows
        # Identical endpoints across recordings must never be joined. Within
        # the last recording, even a one-bit difference interrupts a window.
        series['cow', 'b'][3, 127] = -0.
        batches = multistep._sequences(series)
        self.assertEqual(len(batches[1]), 24)
        self.assertEqual(len(batches[3]), 16)
        self.assertEqual(batches[5][:, 0, 128].tolist(), [0, 1, 2, 3, 10, 11, 12, 13, 23])
        with self.assertRaisesRegex(ValueError, '5-step'):
            multistep._sequences({key: rows[:4] for key, rows in series.items()})

    def test_open_loop_gradients_and_terminal_supervision(self):
        class AddActions:
            def __init__(self):
                self.head = torch.zeros(2, 33, requires_grad=True)

            def encoder(self, x):
                return x[:, :32]

            def predictor(self, za):
                return za[:, :32] + za[:, 32:33]

        for steps in species.HORIZONS:
            net = AddActions()
            seq = torch.zeros(2, steps, 272)
            seq[:, :, 128] = .1
            seq[:, -1, 123] = 1  # Terminal health decreases.
            seq[:, -1, 144 + 56] = .5
            seq.requires_grad_()
            multistep._loss(net, net.encoder, seq).backward()
            # Gradients reach the first action and observation, with no
            # re-encoding or back-propagation through the frozen target.
            self.assertTrue((seq.grad[:, :, 128] > 0).all())
            self.assertTrue((seq.grad[:, 0, :32] > 0).all())
            self.assertFalse(seq.grad[:, 1:, :128].any())
            self.assertFalse(seq.grad[:, :, 144:176].any())
            self.assertLess(net.head.grad[0, 32], 0)
            self.assertLess(net.head.grad[1, 32], 0)

    def test_train_only_updates_and_nan2_export(self):
        torch.manual_seed(123)
        active = species.JEPA()
        active.head = torch.zeros(2, 33)
        original = active.binary(1)

        def recording(distance):
            rows = torch.zeros(24, 272)
            rows[:, 56] = rows[:, 144 + 56] = distance
            rows[::3, 123] = rows[2::3, 144 + 123] = 1
            rows[:, 128] = torch.arange(len(rows)) % 2
            return {('cow', 'flat'): rows}

        train = recording(.25)
        candidate, epoch, base = multistep.fit(active, train, recording(.5), epochs=1)
        # One epoch leaves no checkpoint choice. Different validation data
        # must therefore give identical serialized weights, including the head.
        other, _, _ = multistep.fit(active, train, recording(.75), epochs=1)
        self.assertEqual(active.binary(1), original)
        self.assertEqual(epoch, 1)
        self.assertAlmostEqual(base[0], 1 / 3)
        self.assertEqual(base[1], .25)
        self.assertFalse(torch.equal(active.predictor[0].weight, candidate.predictor[0].weight))
        payload = candidate.binary(2)
        self.assertEqual(payload, other.binary(2))
        # Seven stale epochs must restore the first epoch, including the
        # readouts, even when later checkpoints reduce the readout error
        # at the expense of the required latent checks.
        scores = [(False, .5)] + [(True, .1)] * 7
        with patch.object(multistep, '_score', side_effect=scores) as score:
            restored, chosen, _ = multistep.fit(active, train, recording(.5))
        self.assertEqual(score.call_count, 8)
        self.assertEqual(chosen, 1)
        self.assertEqual(restored.binary(2), payload)
        self.assertEqual(payload[:4], b'NAN2')
        self.assertEqual(len(payload), 62488)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'candidate.bin'
            path.write_bytes(payload)
            loaded, version = species.JEPA.read(path)
            self.assertEqual(loaded.binary(version), payload)


if __name__ == '__main__':
    unittest.main()
