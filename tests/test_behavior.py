import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from behavior_benchmark import hunt_probes, matrix, score, TICKS, SPECIES


def fixture(task):
    c=next(c for c in matrix(7801,task in ('search','occluded')) if c['task']==task)
    return observation(c)


def observation(c):
    start=dict(x=c['x']+.5,y=190,z=c['z']+.5,ground=True,hp=10,managed=True,unsafe=False,
               nativeSkill=False,hunger=c['hunger']*120,fatigue=c['fatigue']*120,goal='IDLE',
               scans=0,seen='none',foodSeen=False,motion='idle',targetHealth=10,targetShift=0,
               targetFrozen=True,changed=0,hits=0,bites=0,resting=0,eating=0)
    raw=dict(c,lineage=c['id'],samples=[dict(start,tick=i,scans=int(i>=2)) for i in range(TICKS+1)])
    return c,raw,raw['samples']


class BehaviorTest(unittest.TestCase):
    def test_measured_probe_orientation(self):
        for case in hunt_probes(38112):
            c,raw,s=observation(case)
            s[2].update(goal='SEARCH')
            with self.assertRaisesRegex(ValueError,'subject rotation'):
                score(c,raw,'rules')
            orientation=dict(yaw=c['yaw'],pitch=0,fixtureYaw=-180,fixturePitch=0)
            s[0]['rotation']=orientation
            score(c,raw,'rules')
            for k in orientation:
                s[0]['rotation']=dict(orientation,**{k:5})
                with self.assertRaisesRegex(ValueError,'rotation'):
                    score(c,raw,'rules')

    def test_matrix(self):
        cases=matrix(7801,False)
        self.assertEqual(len(cases),28)
        self.assertEqual({c['species'] for c in cases if c['task']=='rest'},set(SPECIES))
        self.assertFalse(any(c['hunger'] and c['fatigue'] for c in cases))
        self.assertEqual(len({c['id'] for c in cases}),len(cases))
        harder=matrix(7801,True)
        self.assertEqual({c['species'] for c in harder},set(SPECIES))
        for c in harder:
            self.assertEqual(dict(cases[c['lane']],task=c['task']),c)
            self.assertEqual(c['hunger'],95)

    def test_invalid_controls(self):
        for patch in (dict(fatigue=7200),dict(unsafe=True),dict(hp=9),dict(hunger=5400),
                      dict(nativeSkill=True),dict(targetShift=.1),dict(managed=False),
                      dict(targetFrozen=False),dict(changed=1),dict(ground=False)):
            c,raw,s=fixture('flee')
            s[1].update(patch)
            with self.assertRaises(ValueError):
                score(c,raw,'rules')
        c,raw,s=fixture('rest')
        s.pop(1)
        with self.assertRaises(ValueError):
            score(c,raw,'model')

    def test_sensing_choice_and_motion(self):
        c,raw,s=fixture('flee')
        s[2].update(goal='FLEE',z=c['z']-.6)
        self.assertFalse(score(c,raw,'rules')['success'])
        s[2].update(seen=c['other'],z=c['z']+.5)
        self.assertFalse(score(c,raw,'rules')['success'])
        s[3].update(goal='FLEE',z=c['z']-.6)
        self.assertEqual(score(c,raw,'rules')['end_tick'],3)
        c,raw,s=fixture('hidden')
        s[2].update(goal='EXPLORE')
        self.assertTrue(score(c,raw,'model')['success'])
        s[2].update(seen=c['other'])
        self.assertFalse(score(c,raw,'model')['success'])

    def test_outcomes_not_labels(self):
        c,raw,s=fixture('rest')
        s[2].update(goal='REST',resting=5)
        self.assertFalse(score(c,raw,'model')['success'])
        s[2]['fatigue']-=100
        self.assertTrue(score(c,raw,'model')['success'])
        c,raw,s=fixture('forage')
        s[2].update(goal='FORAGE')
        s[3].update(goal='EAT',eating=5,hunger=8000)
        self.assertFalse(score(c,raw,'model')['success'])
        s[2]['foodSeen']=True
        self.assertTrue(score(c,raw,'model')['success'])
        c,raw,s=fixture('hunt')
        s[2].update(goal='PURSUE',seen=c['other'],hits=1,bites=1,hunger=8400)
        self.assertFalse(score(c,raw,'model')['success'])
        s[2]['targetHealth']=6
        self.assertTrue(score(c,raw,'model')['success'])

    def test_destination_requires_arrival_confirmation(self):
        c,raw,s=fixture('pillar')
        s[2].update(goal='TRAVEL',route='ACTIVE',z=c['z']+7.5)
        s[3].update(route='STALLED')
        self.assertFalse(score(c,raw,'model')['success'])
        s[3]['route']='ARRIVED'
        self.assertTrue(score(c,raw,'model')['success'])

    def test_search_timeout_interruption_and_contact(self):
        c,raw,s=fixture('search')
        for row in s[2:]:
            row['goal']='SEARCH'
        self.assertEqual(score(c,raw,'rules')['outcome'],'timeout')
        s[10]['goal']='EXPLORE'
        self.assertEqual(score(c,raw,'rules')['outcome'],'changed_goal')
        s[10].update(goal='EAT',eating=5,hunger=8500)
        result=score(c,raw,'rules')
        self.assertTrue(result['success'])
        self.assertIsNone(result['seen_tick'])

    def test_occluded_target_cannot_start_visible(self):
        c,raw,s=fixture('occluded')
        s[2].update(seen=c['other'],goal='PURSUE')
        with self.assertRaises(ValueError):
            score(c,raw,'model')
