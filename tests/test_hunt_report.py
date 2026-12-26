import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import compare_species as compare
from compare_species import ARMS, bench
import hunt_report


def evidence(mode):
    seed=38311
    data=dict(seeds=[seed],hunt_search_mode=mode,food_search_mode='off',pairs=[],probes=[],
              sha256={},versions={},ticks=240,deadlines=bench.LIMIT,settings=compare.EXPECTED,
              mode='FULL',memory='off',rebirth=0,floor='sample')
    for key,cases in [('pairs',bench.matrix(seed,False)+bench.matrix(seed,True)),
                      ('probes',bench.hunt_probes(seed))]:
        for c in cases:
            pair=dict(c,seed=seed,start_sha256='a'*64)
            pair['observed_rotation']=dict(yaw=c.get('yaw',0),pitch=0,fixtureYaw=180,fixturePitch=0)
            for arm in ARMS:
                if c['task']=='occluded':
                    pair[arm]=dict(outcome='timeout',seen_tick=None,hit_tick=None,success=False,end_tick=240,
                                   bites=0,target_damage=0,work=dict(discovery_decisions=24))
                else:
                    pair[arm]=dict(success=True,end_tick=10)
            data[key].append(pair)
    return data


class HuntReportTest(unittest.TestCase):
    def test_complete_matrix(self):
        off,on=evidence('off'),evidence('on')
        row=on['probes'][0]['candidate']
        row.update(seen_tick=22,hit_tick=32,success=True,outcome='success',end_tick=32)
        row['work']=dict(discovery_decisions=3,after_sighting_decisions=1)
        result=hunt_report.report(off,on)
        self.assertEqual((result['paired'],result['probes']),(34,8))
        self.assertEqual(result['groups']['other']['rules']['attempts'],32)
        self.assertEqual(result['groups']['reachable']['rules']['attempts'],8)
        self.assertEqual(result['groups']['alternate']['rules']['attempts'],6)
        self.assertEqual(result['groups']['reachable']['candidate']['both_completed']['count'],0)
        wolf=result['groups']['left:wolf']['candidate']
        self.assertEqual(wolf['gains'],1)
        self.assertEqual(wolf['on']['median_hit_tick'],32)
        self.assertEqual(wolf['off']['failures'],dict(timeout=1))
        self.assertEqual(wolf['on']['discovery_decisions'],3)
        on['pairs'][0]['original'].update(end_tick=18,outcome='success')
        regression=hunt_report.report(off,on)['other_regressions']
        self.assertEqual(len(regression),1)
        self.assertEqual(regression[0]['arm'],'original')

    def test_starts_and_sealed_probes(self):
        off,on=evidence('off'),evidence('on')
        for summary in (off,on):
            summary['probes'][0]['observed_rotation']['yaw']=0
        with self.assertRaisesRegex(ValueError,'subject rotation'):
            hunt_report.report(off,on)
        off,on=evidence('off'),evidence('on')
        for field,value in [('start_sha256','b'*64),('layout','right'),('yaw',180)]:
            changed=copy.deepcopy(on)
            changed['probes'][0][field]=value
            with self.assertRaises(ValueError):
                hunt_report.report(off,changed)
        on['probes'][-1]['rules']['seen_tick']=15
        with self.assertRaisesRegex(ValueError,'negative control'):
            hunt_report.report(off,on)
        on['probes'].pop()
        with self.assertRaises(ValueError):
            hunt_report.report(off,on)

    def test_controls_and_history(self):
        for seed in (*range(38201,38206),*range(38301,38306),*range(38321,38326)):
            with self.assertRaises(ValueError):
                compare.validate_seeds([seed])
        self.assertEqual(compare.suites({}),('baseline','challenge'))
        self.assertEqual(compare.suites(dict(hunt_search='off')),('baseline','challenge','probes'))
        meta=dict(sha256=dict(original='a'),versions=dict(original=1),food_search='off',hunt_search='on')
        before=dict(compare.EXPECTED,food_search='off',wolf_skills='off',hunt_search='on',
                    model='1/planner',floor='sample',predictions='0')
        control=dict(before=before,after=dict(before),weights='a')
        self.assertEqual(compare.check_control(control,'rules',meta),0)
        control['after']['hunt_search']='off'
        with self.assertRaises(ValueError):
            compare.check_control(control,'rules',meta)
