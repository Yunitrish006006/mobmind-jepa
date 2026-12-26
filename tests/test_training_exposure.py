"""Exposure selection and open-loop metrics on synthetic transitions."""
import unittest

import torch

from training import exposure as study, exposure_metrics as metrics


class TrainingExposureTest(unittest.TestCase):
    def test_metadata_rejects_missing_pairs_or_test_leakage(self):
        p = study.protocol
        meta = dict(splits=p.SPLITS, reserved=p.RESERVED, worlds=[dict(seed=seed) for seed in p.SEEDS],
                    scenes=list(p.SCENES), repeats=p.REPEATS, durations=p.DURATIONS)
        study.verify(meta)
        for change in [dict(scenes=meta['scenes'][:-1]), dict(reserved=p.SEEDS[-1]),
                       dict(splits=dict(p.SPLITS, train=[38301, 38304]))]:
            with self.assertRaises(ValueError):
                study.verify(meta | change)

    def test_never_bridge_repeated_ids_or_controls(self):
        series = {('villager', (38301, scene)): torch.zeros(3, 272) for scene in study.protocol.SCENES}
        self.assertEqual(len(study.sequences(series, 5)), 0)
        self.assertEqual(len(study.sequences(study.split_condition(series, 'contact'), 3)), len(series) // 2)
        self.assertEqual(len(study.sequences(study.split_condition(series, 'safe'), 3)), len(series) // 2)

    def test_input_label_conflicts_include_all_actions_but_no_future_observations(self):
        batch = torch.zeros(4, 5, 272)
        batch[0, -1, 271] = 1
        batch[1, 3, 128] = 1
        batch[2, 0, 60] = 1
        batch[3, -1, 199] = 1
        self.assertEqual(study.conflicts(batch), dict(mixed_inputs=1, windows=2, events=1, minimum_errors=1))

    def test_version_skips_launcher_settings(self):
        lines = ['Picked up JAVA_TOOL_OPTIONS: -Djava.io.tmpdir=private', 'openjdk version "25"']
        self.assertEqual(metrics.java_version_line(lines), lines[-1])
        with self.assertRaises(ValueError):
            metrics.java_version_line(lines[:1])

    def test_fixed_alarm_uses_class_denominators_and_includes_boundary(self):
        values = metrics.alarms(torch.tensor([.5, .49, .9, .1, .3]), torch.tensor([0, 1, 1, 0, 0]))
        self.assertEqual(values, dict(cutoff=.5, positives=2, negatives=3, false_positives=1, false_negatives=1))

    def test_coverage_uses_last_labels_within_each_cohort(self):
        p = study.protocol
        observations, worlds = {}, []
        for seed in p.SPLITS['valid']:
            counts = []
            for scene in ['reed-0-safe', 'reed-0-contact']:
                rows = torch.zeros(5, 272)
                if scene.endswith('-contact'):
                    rows[0, 271] = 1
                    rows[1:, 127] = rows[1:, 271] = 1
                    rows[-1, 123] = 1
                    rows[-2, 267] = 1
                sources = {}
                for name in study.s.SOURCES.values():
                    observations[name, (seed, scene)] = rows
                    sources[name] = dict(rows=5, heat_injuries=3, unlabelled_heat=1)
                counts.append(dict(scene=scene, sources=sources))
            worlds.append(dict(seed=seed, protocol=p.cohort(seed), sessions=counts))
        result = study.coverage(observations, dict(worlds=worlds), 'valid')
        for cohort, n in [('bank', 1), ('central', 1), ('combined', 2)]:
            stat = result[cohort]['species']['villager']
            self.assertEqual(stat['heat'], n * 3)
            self.assertEqual(stat['unlabelled'], n)
            self.assertEqual(stat['contact'][1]['events'], n * 2)
            self.assertEqual(stat['contact'][5]['events'], n)

    def test_weighted_negative_fit_keeps_both_outcomes(self):
        x = torch.ones(24, 1)
        labels = torch.arange(24) < 4
        mask = torch.arange(24) >= 12
        ordinary = study.fit_risk(x, labels, mask, 1).sigmoid().item()
        weighted = study.fit_risk(x, labels, mask, 2).sigmoid().item()
        self.assertAlmostEqual(ordinary, 4 / 24)
        self.assertAlmostEqual(weighted, 4 / 36)
