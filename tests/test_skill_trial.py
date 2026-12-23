from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from skill_trial import choice, check_pair, episode, POLICIES, VERSION


class SkillTrialTest(unittest.TestCase):
    def test_only_model_scores_both_and_ties_keep_priority(self):
        control = dict(model_calls=0, trial_version=0)
        self.assertEqual(choice('rule', control), 'FOLLOW_OWNER')
        self.assertEqual(choice('breed', control), 'BREED')
        runtime=dict(control,wolf_calls=2,wolf_follow=.1,wolf_breed=.2)
        self.assertEqual(choice('runtime',runtime),'BREED')
        self.assertEqual(choice('runtime',dict(runtime,wolf_breed=.1)),'FOLLOW_OWNER')
        with self.assertRaises(RuntimeError):
            choice('runtime',dict(runtime,wolf_calls=0))
        model = dict(model_calls=2, trial_version=VERSION, follow_space=.4, follow_risk=.05,
                     follow_utility=.04, breed_space=.5, breed_risk=.05, breed_utility=.075)
        self.assertEqual(choice('model', model), 'BREED')
        for value in (.04, .03):
            self.assertEqual(choice('model', dict(model, breed_utility=value)), 'FOLLOW_OWNER')
        for change in (dict(model_calls=0), dict(model_calls=1), dict(model_calls=4),
                       dict(trial_version=VERSION+1), dict(follow_space=-.01),
                       dict(breed_risk=1.1), dict(breed_utility=float('nan'))):
            with self.assertRaises(RuntimeError):
                choice('model', dict(model, **change))
        with self.assertRaises(RuntimeError):
            choice('rule', model)

    def test_compare_all_arms_with_matching_inputs(self):
        rows = [dict(policy=p, scene='open', side=-1, lineage='a', observation=11,
                     legal=['FOLLOW_OWNER', 'BREED'], grounded=True, start_tick=2, follow_turn=-.5,
                     breed_turn=0.) for p in POLICIES]
        check_pair(rows)
        with self.assertRaises(RuntimeError):
            check_pair(rows[:-1])
        for field in rows[0]:
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                check_pair([dict(rows[0], **{field: False if field == 'grounded' else 'mismatch'}), *rows[1:]])

    def test_next_tick_interrupt_and_single_scoring_pass(self):
        before = dict(model_calls='2', trial_version=str(VERSION), follow_space='.5', follow_risk='.05',
                      follow_utility='.075', breed_space='.4', breed_risk='.05', breed_utility='.04',
                      selected='FOLLOW_OWNER', goal='follow_owner', driver='native', reason='active',
                      skill_ticks='1', trial_tick='3', lineage='a', legal='FOLLOW_OWNER,BREED',
                      start_tick='2', observation='123', parity='0', grounded='true',
                      follow_turn='-.5', breed_turn='0')
        after = dict(before, damage='1', goal='flee', driver='jepa', reason='flee', end_tick='4',
                     success='false', first_path='0', path_done='false')
        with patch('skill_trial.inspect', side_effect=[before, after]), patch('builtins.print'):
            row = episode(Mock(), 1, 'damage', 'model', 1, 42)
            self.assertEqual(row['damage_to_flee_ticks'], 1)
        for change in (dict(end_tick='5'), dict(damage='0'), dict(goal='follow_owner'),
                       dict(driver='native'), dict(model_calls='4')):
            with patch('skill_trial.inspect', side_effect=[before, dict(after, **change)]), self.assertRaises(RuntimeError):
                episode(Mock(), 1, 'damage', 'model', 1, 42)

    def test_runtime_rejects_rescoring_and_duplicate_birth(self):
        before=dict(model_calls='0',trial_version='0',wolf_calls='2',wolf_follow='.1',wolf_breed='.2',
                    selected='BREED',goal='breed',driver='native',reason='active',skill_ticks='1',
                    trial_tick='3',lineage='a',legal='FOLLOW_OWNER,BREED',start_tick='2',
                    observation='123',parity='0',grounded='true',follow_turn='0',breed_turn='.5')
        after=dict(before,goal='follow_owner',reason='puppy',end_tick='64',success='true',
                   first_path='0',path_done='true',end_calls='2',puppies='1')
        for invalid in (dict(end_calls='4'),dict(puppies='2')):
            with patch('skill_trial.inspect',side_effect=[before,dict(after,**invalid)]), self.assertRaises(RuntimeError):
                episode(Mock(),1,'open','runtime',1,42,face_owner=True)
        with patch('skill_trial.inspect',side_effect=[before,after]), patch('builtins.print'):
            b=Mock()
            result=episode(b,1,'open','runtime',1,42,face_owner=True)
            self.assertIn('Rotation:[-90f',b.batch.call_args.args[-1])
            self.assertEqual(result['end_calls'],2)
            self.assertEqual(result['puppies'],1)
