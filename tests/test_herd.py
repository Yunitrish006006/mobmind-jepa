"""Regression checks for paired inputs, controls and the predeclared herd endpoint."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import herd_report as hr


class HerdReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=json.loads((ROOT/'docs/benchmarks/v090/herd.json').read_text())

    def test_reconstruct(self):
        obj=self.report
        hr.verify(obj,obj['jar'],obj['model'])
        self.assertEqual(len(obj['trials']),12)
        self.assertEqual(len(obj['trials'][0]['results']),22)
        self.assertEqual(obj['summary']['alarm']['risk']['n'],16)
        self.assertEqual(obj['summary']['alarm']['terrain']['pulse']['n'],8)

    def test_unpaired_trials_and_wrong_artifact(self):
        obj=deepcopy(self.report)
        with self.assertRaises(ValueError):
            hr.verify(obj,'0'*64,obj['model'])
        obj['trials'][0]['fixture']='a'*64
        with self.assertRaises(ValueError):
            hr.verify(obj,obj['jar'],obj['model'])
        obj=deepcopy(self.report)
        obj['dev']=True
        with self.assertRaises(ValueError):
            hr.verify(obj,obj['jar'],obj['model'])

    def test_invalid_controls(self):
        for name,key,value in [('relay','relayVisible',[]),('stranger','peerDirect',None),
                               ('choice','visible',[1]),('pain','damage1','')]:
            with self.subTest(name=name):
                obj=deepcopy(self.report)
                arm=next(t for t in obj['trials'] if t['mode']=='alarm')
                next(row for row in arm['results'] if row['test']==name)[key]=value
                obj['summary']=hr.summary(obj['trials'])
                with self.assertRaises(ValueError):
                    hr.verify(obj,obj['jar'],obj['model'])

    def test_full_denominator_and_separation(self):
        risk=self.report['summary']['alarm']['risk']
        self.assertEqual(risk['survivingPairs']+risk['split']-risk['apart80'],risk['n'])
        self.assertLessEqual(risk['receiverHurt'],risk['hurt'])
        pulse=self.report['summary']['paired']['off']['pulse']
        for counts in pulse.values():
            self.assertEqual(sum(counts.values()),8)

    def test_unsupported_warning_and_failed_relay_opportunity(self):
        for case,key,value in [('relay','active',False),('relay','relayTick',7),
                               ('wolf','initialSight',True),('blind','alarm',1),
                               ('relay','published',1),('choice','before',0)]:
            with self.subTest(case=case,key=key):
                obj=deepcopy(self.report)
                arm=next(t for t in obj['trials'] if t['mode']=='alarm')
                next(row for row in arm['results'] if row['test']==case)[key]=value
                obj['summary']=hr.summary(obj['trials'])
                with self.assertRaises(ValueError):
                    hr.verify(obj,obj['jar'],obj['model'])

    def test_reject_missing_or_stale_summary(self):
        obj=deepcopy(self.report)
        obj['summary']['alarm']['risk']['hurt']+=1
        with self.assertRaises(ValueError):
            hr.verify(obj,obj['jar'],obj['model'])
        obj['trials'].pop()
        with self.assertRaises(ValueError):
            hr.verify(obj,obj['jar'],obj['model'])


if __name__=='__main__':
    unittest.main()
