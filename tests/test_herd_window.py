"""Recompute the exploratory trials independently of the 264-trial gate."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import herd_window as hw


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT/'docs/benchmarks/v090/window.json').read_text())

    def test_matrix(self):
        data = self.data
        hw.verify(data,data['jar'],data['model'])
        for mode in hw.bench.MODES:
            group = data['summary'][mode]
            self.assertEqual(group['total']['n'],16)
            self.assertEqual([w['n'] for w in group['windows'].values()],[4]*4)
            self.assertEqual(group['total']['anyHurt'],sum(w['anyHurt'] for w in group['windows'].values()))
            self.assertEqual(group['total']['split']-group['total']['apart80'],
                             16-group['total']['survivingPairs'])
        for baseline in data['summary']['paired'].values():
            self.assertEqual(sum(baseline['receiverHurt'].values()),16)

    def test_invalid_pair(self):
        for key,value in [('duration',11),('removed',9),('targets',[2,2]),('visible',[]),
                          ('side',1),('before',6)]:
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data['trials'][0]['results'][0][key] = value
                with self.assertRaises(ValueError):
                    hw.verify(data,data['jar'],data['model'])
        data = deepcopy(self.data)
        animal = data['trials'][0]['results'][0]['start'][0]
        animal['temperament'] += 1
        with self.assertRaises(ValueError):
            hw.verify(data,data['jar'],data['model'])

    def test_truncated_or_stale(self):
        data = deepcopy(self.data)
        data['trials'][-1]['results'].pop()
        with self.assertRaises(ValueError):
            hw.verify(data,data['jar'],data['model'])
        data = deepcopy(self.data)
        with self.assertRaises(ValueError):
            hw.verify(data,'0'*64,data['model'])
        with self.assertRaises(ValueError):
            hw.verify(data,data['jar'],'0'*64)
        data['summary']['alarm']['total']['hurt'] += 1
        with self.assertRaises(ValueError):
            hw.verify(data,data['jar'],data['model'])

    def test_attacker_and_health(self):
        data = deepcopy(self.data)
        cow = next(r['receiver'] for t in data['trials'] for r in t['results']
                   if r['receiver']['hits'] and r['receiver']['hits'][0][2]=='mob')
        cow['hits'][0][3] = -1
        with self.assertRaises(ValueError):
            hw.verify(data,data['jar'],data['model'])
        cow['hits'].clear()
        with self.assertRaises(ValueError):
            hw.verify(data,data['jar'],data['model'])


if __name__=='__main__':
    unittest.main()
