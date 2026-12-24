import copy
from pathlib import Path
import unittest
from unittest.mock import patch

import torch

from training import banks


class TrainingBanksTest(unittest.TestCase):
    def setUp(self):
        self.manifest = dict(
            splits=banks.SPLITS,
            reserved=banks.RESERVED,
            scenes=['reed-bank-safe', 'reed-bank-contact'],
            worlds=[dict(seed=seed) for seeds in banks.SPLITS.values() for seed in seeds],
        )

    def test_require_exact_seed_splits_and_scene_pairs(self):
        self.assertEqual(banks.bank_layouts(self.manifest), ['reed-bank'])
        for change in (dict(splits={**banks.SPLITS, 'train': [38204, 38202]}),
                       dict(reserved=38204), dict(worlds=self.manifest['worlds'][:-1]),
                       dict(scenes=['reed-bank-safe']), dict(scenes=['reed-bank-safe'] * 2),
                       dict(scenes=['reed-bank-safe', 'reed-bank-pulse']),
                       dict(scenes=['../reed-bank-safe', '../reed-bank-contact'])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                banks.bank_layouts(self.manifest | change)

    def test_historical_reads_skip_pulse_and_test_files(self):
        worlds = []
        for seed in banks.habitats.SEEDS:
            sessions = [dict(scene=scene, lost=[]) for scene in banks.habitats.SCENES]
            worlds.append(dict(seed=seed, sessions=sessions, players=0, dropped=0,
                               runtime={'jepa/active.bin': 'active'}))
        calls = []

        def recording(path, seed, scene):
            calls.append((path, seed, scene))
            return dict(scene=scene)

        with patch.object(banks.habitat_export, 'recording', side_effect=recording), \
             patch.object(banks, 'append_session'):
            for split in ('train', 'valid'):
                banks.load_history_split(Path('history'), dict(worlds=worlds), split, 'active')
            with self.assertRaises(ValueError):
                banks.load_history_split(Path('history'), dict(worlds=worlds), 'test', 'active')
        expected = [(Path('history') / str(seed) / (scene + '.jep'), seed, scene)
                    for split in ('train', 'valid') for seed in banks.habitats.SPLITS[split]
                    for scene in banks.HISTORY_SCENES]
        self.assertEqual(calls, expected)
        self.assertIn('wild', banks.HISTORY_SCENES)
        self.assertFalse(any(scene.endswith('-pulse') for _, _, scene in calls))

    def test_bank_loader_checks_only_requested_world_and_recording_hash(self):
        meta = copy.deepcopy(self.manifest)
        runtime = {'jepa/active.bin': 'active'}
        sources = {name: dict(rows=1, damage_events=0) for name in banks.species.SOURCES.values()}
        seed = banks.SPLITS['valid'][0]
        scenes = meta['scenes']
        rows = len(sources)
        meta['worlds'][0]['runtime'] = runtime
        meta['worlds'][2].update(runtime=runtime, players=0, dropped=0, rows=2 * rows,
                                 sessions=[dict(scene=scene, rows=rows, sources=sources, sha256='good')
                                           for scene in scenes])
        folder = Path('banks')
        files = [folder / str(seed) / (scene + '.jep') for scene in scenes]
        with patch.object(Path, 'glob', return_value=files), \
             patch.object(banks.habitats.cap, 'summarize', return_value=dict(rows=rows, sources=sources)) as verify, \
             patch.object(banks.habitat_export, 'sha', side_effect=['good', 'bad']), \
             patch.object(banks, 'append_session') as append:
            with self.assertRaisesRegex(ValueError, 'recording differs'):
                banks.load_bank_split(folder, meta, 'valid', 'active')
        self.assertEqual([call.args for call in verify.call_args_list], [(file, seed) for file in files])
        self.assertEqual(append.call_count, 1)

    def test_pairing_never_creates_windows_across_recording_boundaries(self):
        series = {}
        for seed in banks.SPLITS['train']:
            for index, scene in enumerate(self.manifest['scenes']):
                for name in ('cow', 'wolf'):
                    rows = torch.zeros(6, 272)
                    rows[:, 128] = seed * 10 + index
                    series[name, (seed, scene)] = rows
        safe = banks.groups(series, 'cow', 'reed-bank', 'safe', 5)
        contact = banks.groups(series, 'cow', 'reed-bank', 'contact', 5)
        paired = banks.groups(series, 'cow', 'reed-bank', 'paired', 5)
        self.assertEqual((len(safe), len(contact), len(paired)), (4, 4, 8))
        self.assertTrue((paired[:, :, 128] == paired[:, :1, 128]).all())

    def test_no_damage_stays_insufficient_with_measured_errors(self):
        sequences = torch.zeros(12, 1, 272)

        def estimate(risk):
            return torch.tensor([risk, 0.]).expand(12, 2)

        with patch.object(banks.species, 'rollout',
                          side_effect=[estimate(.1), estimate(.05), estimate(.01)]):
            cell = dict(steps=1, **banks.compare(sequences, None, None, None, (.2, .2)))
        summary = banks.summarize([cell])
        self.assertEqual((cell['damage_events'], cell['no_damage']), (0, 12))
        self.assertFalse(cell['passed'])
        self.assertLess(cell['candidate']['brier'], cell['active']['brier'])
        self.assertEqual(summary['insufficient'], 1)
        self.assertEqual(summary['regressions']['v081']['brier'], 1)


if __name__ == '__main__':
    unittest.main()
