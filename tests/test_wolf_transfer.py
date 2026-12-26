from itertools import product
from pathlib import Path
import math
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from wolf_transfer import (FACES, LAYOUTS, PAIR_KEYS, POLICIES, RANGES, SEEDS, WALLS,
                           cases, check, check_clearance, geometry, prefer, summarize)


class WolfTransferTest(unittest.TestCase):
    def test_balanced_and_legal(self):
        scenarios = [c for seed in SEEDS for c in cases(seed)]
        combinations = list(product(LAYOUTS, RANGES, FACES, (False, True), WALLS+('damage',)))
        self.assertCountEqual([tuple(c[k] for k in ('layout','distance','face','moving','scene'))
                               for c in scenarios], combinations)
        for case in scenarios:
            owner, mate = geometry(case)
            self.assertGreater(math.hypot(*owner), 10)
            self.assertLess(math.hypot(*owner), 12)
            self.assertLess(math.hypot(*mate), 8)

    def test_walls_clear_whole_target_body(self):
        for seed in SEEDS:
            for case in cases(seed):
                check_clearance(case)
        # The earlier 1.25-block script clipped the left wall while the
        # center still looked legal. Regress both straight and inclined paths.
        with patch('wolf_transfer.STEPS', (.25,.5,.5)):
            for layout in LAYOUTS:
                with self.subTest(layout=layout), self.assertRaises(RuntimeError):
                    check_clearance(dict(scene='mate_blocked', layout=layout,
                                         distance='far', moving=True))

    def test_score_ties_and_sensor_disagreements(self):
        base = dict(model_calls=0, trial_version=0, wolf_calls=2, wolf_follow=.1, wolf_breed=.2)
        self.assertEqual(prefer('v081', base), 'BREED')
        for a,b in product(('false','true'), repeat=2):
            probe = dict(base, wolf_rays=2, follow_blocked=a, breed_blocked=b)
            self.assertEqual(prefer('probe', probe), 'BREED' if a==b or a=='true' else 'FOLLOW_OWNER')
            sensor = dict(model_calls=0, trial_version=0, follow_blocked=a, breed_blocked=b)
            self.assertEqual(prefer('sight', sensor), 'BREED' if a!=b and a=='true' else 'FOLLOW_OWNER')
            with self.assertRaises(RuntimeError):
                prefer('v081', probe)
            with self.assertRaises(RuntimeError):
                prefer('rule', probe)
            with self.assertRaises(RuntimeError):
                prefer('probe', dict(probe,wolf_rays=4))

    def test_mismatched_trials_fail_closed(self):
        rows = [dict.fromkeys(PAIR_KEYS, 'same') | dict(policy=p, follow=.1, breed=.2,
                follow_blocked=True, breed_blocked=False) for p in POLICIES]
        check(rows)
        for key in (*PAIR_KEYS, 'policy', 'follow', 'breed', 'follow_blocked', 'breed_blocked'):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                check([*rows[:-1], dict(rows[-1], **{key:'different'})])


    def test_reported_first_choice_and_paired_outcomes(self):
        root = Path(__file__).resolve().parents[1]/'docs/benchmarks/v084'
        report = json.loads((root/'wolf.json').read_text())
        cohorts = report['groups']
        self.assertEqual(len(cohorts),64)
        self.assertEqual(report['summary'],summarize(cohorts))
        self.assertEqual(len(report['active_pairs']),6)
        for family in report['active_pairs']:
            self.assertEqual((family['breeding_parents'],family['wolves'],family['puppies']), (2,3,1))
            self.assertLess(family['age'],0)
        for group in cohorts:
            self.assertEqual(group['legal'], 'FOLLOW_OWNER,BREED')
            self.assertEqual(group['subject'],group['lineage'])
            self.assertEqual(group['grounded'],'true')
            arms = group['arms']
            self.assertEqual(set(arms), set(POLICIES))
            for policy,row in arms.items():
                self.assertEqual(row['calls'], 2 if policy in ('probe','v081') else 0)
                self.assertEqual(row['rays'], 2 if policy in ('probe','sight') else 0)
                if group['scene']=='damage':
                    self.assertEqual((row['damage_to_flee_ticks'],row['reason']), (1,'flee'))
                else:
                    self.assertEqual(row['success'],row['reason'] in ('puppy','reached_owner'))
                    self.assertEqual(row['puppies'],int(row['reason']=='puppy'))
            for goal in ('follow','breed'):
                self.assertEqual(arms['probe'][goal],arms['v081'][goal])
                self.assertEqual(arms['probe'][goal+'_blocked'],arms['sight'][goal+'_blocked'])
        pairs = json.loads((root/'wolf-pairs.json').read_text())
        self.assertEqual(pairs['protocol_sha256'],report['protocol_sha256'])
        self.assertEqual(len(pairs['pairs']),10)
        for pair in pairs['pairs'].values():
            arms = [g['arms'] for g in cohorts if g['scene']!='damage']
            diffs = [int(a[pair['candidate']]['success'])-int(a[pair['reference']]['success']) for a in arms]
            self.assertEqual((pair['wins'],pair['ties'],pair['losses']),
                             (diffs.count(1),diffs.count(0),diffs.count(-1)))
