import json
from pathlib import Path
import runpy
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'tests')]
import core_behavior as core
from test_behavior import fixture


def paired():
    rows = []
    for seed in core.SEEDS:
        for challenge in (False, True):
            for case in core.bench.matrix(seed, challenge):
                row = dict(seed=seed, **case)
                for build in core.BUILDS:
                    row[build] = {arm:dict(success=True, injured=False, died=False, fixture_died=False)
                                  for arm in core.bench.ARMS}
                rows.append(row)
    return rows


class CoreBehaviorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = ROOT/'build/quality091'
        cls.tmp.mkdir(parents=True, exist_ok=True)

    def test_complete_matrix_by_species_and_arm(self):
        rows = paired()
        summary, failures = core.compare(rows)
        self.assertEqual(failures, [])
        self.assertEqual(set(summary), set(core.bench.SPECIES))
        self.assertEqual(sum(s['model']['count'] for s in summary.values()), 102)
        self.assertEqual(summary['cow']['model']['baseline']['ate'], 9)
        self.assertEqual(summary['cow']['model']['baseline']['escaped'], 3)
        self.assertEqual(summary['wolf']['model']['baseline']['hunted'], 6)
        for bad in [[], rows[:-1], rows[:-1] + rows[:1]]:
            with self.assertRaisesRegex(ValueError, 'matrix'):
                core.compare(bad)

    def test_success_harm_and_death_cannot_be_pooled(self):
        for change in [dict(success=False), dict(injured=True), dict(died=True)]:
            rows = paired()
            rows[0]['candidate']['model'].update(change)
            rows[1]['baseline']['model']['success'] = False
            rows[0]['baseline']['rules']['success'] = False
            _, failures = core.compare(rows)
            self.assertEqual([(r['species'], r['arm']) for r in failures], [('villager','model')])

    def test_rest_gain_cannot_mask_an_outcome_loss(self):
        for task, metric in [('contact','ate'), ('flee','escaped'), ('hunt','hunted')]:
            rows = paired()
            lost = next(r for r in rows if r['task'] == task)
            gained = next(r for r in rows if r['task'] == 'rest' and r['species'] == lost['species'])
            gained['baseline']['model']['success'] = False
            lost['candidate']['model']['success'] = False
            _, failures = core.compare(rows)
            self.assertEqual(failures[0]['delta']['success'], 0)
            self.assertEqual(failures[0]['delta'][metric], -1)

    def test_follow_up_health_includes_ticks_after_success(self):
        case, raw, samples = fixture('flee')
        samples[2].update(goal='FLEE', seen=case['other'], z=case['z']-1)
        samples[-1]['hp'] = 0
        self.assertTrue(core.bench.score(case, raw, 'model')['success'])
        self.assertEqual(core.health(samples), dict(injured=True, died=True, fixture_died=False))
        for bad in [dict(scans=0), dict(x=float('nan')), dict(hits=-1), dict(managed='true')]:
            with self.assertRaises(ValueError):
                core.health([*samples[:-1], dict(samples[-1], **bad)])

    def test_unmatched_start_across_builds(self):
        with patch.object(core, 'inputs', return_value=dict(baseline='a', candidate='b')), \
                patch.object(core, 'read_world', side_effect=[([dict(initial=1)], {}), ([dict(initial=2)], {})]):
            with self.assertRaisesRegex(ValueError, 'unmatched starts'):
                core.report(Path('.'), {})

    def test_inactive_model_changed_samples_and_social_activity(self):
        with tempfile.TemporaryDirectory(dir=self.tmp) as root:
            lab = Path(root)
            path = lab/'basic-model.json'
            core.write(path, {})
            before = dict(core.CONTROL, actors='34', predictions='0')
            after = dict(before, predictions='100')
            cases = core.bench.matrix(7801, False)
            def check(**updates):
                control = dict(before=before, after=dict(after, **updates), sha256=sha)
                return core.read_trial(lab, control, 'basic', 'model', cases)
            sha = core.digest(path)
            self.assertEqual(check(), ({}, 100))
            for bad in [dict(social='alarm'), dict(social_bonds='1'), dict(predictions='0'),
                        dict(failures='1'), dict(workers='1'), dict(food_search='on')]:
                with self.assertRaises(ValueError):
                    check(**bad)
            path.write_text('[]')
            with self.assertRaisesRegex(ValueError, 'changed observations'):
                check()

    @patch.object(core, 'runtime')
    def test_interrupt_requires_predictions_and_active_weight_version(self, _):
        with tempfile.TemporaryDirectory(dir=self.tmp) as root:
            lab = Path(root)
            for update in [dict(predictions='0'), dict(model='other/planner')]:
                stats = dict(core.CONTROL, actors='100', predictions='1')
                stats.update(update)
                core.write(lab/'controls.json', dict(stats=stats))
                with self.assertRaises(ValueError):
                    core.read_interrupt(lab, 'jar')

    @patch.object(core, 'runtime')
    def test_tier_requires_both_boots_and_all_passes(self, _):
        with tempfile.TemporaryDirectory(dir=self.tmp) as root:
            root = Path(root)
            lab = root/'build/rebirth-isolated'
            lab.mkdir(parents=True)
            log = '[JEPA] profile=ECO spatial=auto spatial_indexed=23 spatial_mismatch=0 ' + ' '.join(
                f'{k}={v}' for k,v in core.OFF.items())
            for name in ('before.log', '3201.log'):
                (lab/name).write_text(log)
            def read(passes):
                path = root/'tier.log'
                path.write_text('\n'.join('PASS ' + s + (' 190' if i == 5 else '')
                                          for i,s in enumerate(passes)))
                core.write(root/'controls.json', dict(sha256=core.digest(path)))
                return core.read_tier(root, 'jar')
            self.assertEqual(read(core.TIER)['cow_rows'], 190)
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                read(core.TIER[:-1])
            (lab/'3201.log').write_text(log.replace('indexed=23', 'indexed=0'))
            self.assertEqual(read(core.TIER)['peak_spatial_indexed'], 23)
            for old, new in [('indexed=23','indexed=0'), ('mismatch=0','mismatch=1'), ('auto','off')]:
                (lab/'before.log').write_text(log.replace(old, new))
                with self.assertRaises(ValueError):
                    read(core.TIER)
            (lab/'before.log').write_text(log)
            (lab/'3201.log').write_text(log.replace('social=off', 'social=familiar'))
            with self.assertRaisesRegex(ValueError, 'social'):
                read(core.TIER)

    def test_recording_rejects_travel_or_another_motivation(self):
        # Avoid importing capture.py, which otherwise creates a server lab.
        stub = SimpleNamespace(actor=None, batch=Mock(), begin=None, c=None, lab=self.tmp, step=Mock())
        with patch.dict(sys.modules, needs_test=stub):
            fixture = runpy.run_path(str(ROOT/'tools/tier_test.py'))
        quiet = dict(goal='search', route='none', motion='walk', skill_starts='0',
                     damage='0', driver='jepa', food_seen='false', seen='none', tier='far')
        herd = {i:quiet for i in range(20)}
        with patch.dict(fixture['recording_herd'].__globals__, herd=lambda: herd):
            fixture['recording_herd']()
        commands = [cmd for call in stub.batch.call_args_list for cmd in call.args]
        self.assertEqual(sum(cmd.startswith('fill ') for cmd in commands), 20)
        self.assertEqual(len({cmd for cmd in commands if cmd.startswith('summon cow ')}), 20)
        self.assertIn('execute as @e[tag=tier_herd] run jepa needs 95 0', commands)
        for change in [dict(goal='return'), dict(route='active'), dict(motion='navigate'),
                       dict(skill_starts='1'), dict(damage='1'), dict(seen='wolf')]:
            with self.assertRaises(AssertionError):
                fixture['check_search']({0:dict(quiet, **change)})

    @patch.object(core, 'runtime')
    @patch.object(core, 'tier')
    def test_only_retry_failed_tier_and_preserve_evidence(self, run, _):
        with tempfile.TemporaryDirectory(dir=self.tmp) as folder:
            root = Path(folder)
            old = root/'tier'
            (old/'build/rebirth-failed').mkdir(parents=True)
            log = old/'tier.log'
            log.write_text('AssertionError: 146\n')
            jar = root/'candidate.jar'
            jar.write_bytes(b'candidate')
            core.tier_retry(root, jar)
            run.assert_called_once_with(root/'tier-retry', jar)
            self.assertEqual(log.read_text(), 'AssertionError: 146\n')
            (root/'tier-retry').mkdir()
            with self.assertRaisesRegex(ValueError, 'incomplete run'):
                core.tier_retry(root, jar)
            with patch.object(core, 'read_tier', return_value={'cow_rows':180}) as read:
                result = core.tier_result(root, core.digest(jar))
            read.assert_called_once_with(root/'tier-retry', core.digest(jar))
            self.assertEqual(result['previous_failed_log_sha256'], core.digest(log))


if __name__ == '__main__':
    unittest.main()
