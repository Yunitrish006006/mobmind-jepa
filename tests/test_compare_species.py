import json
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from test_behavior import observation
import compare_species as compare
import food_report
from behavior_benchmark import matrix, SPECIES, scored_pairs


def weights(version, weight):
    payload = struct.pack('>f', weight) * 15618
    return struct.pack('>4sqI', b'NAN2', version, zlib.crc32(payload)) + payload


def data(seed, challenge):
    rows = {}
    for case in matrix(seed, challenge):
        _, raw, samples = observation(case)
        if case['task'] == 'rest':
            samples[2].update(goal='REST', fatigue=9000, resting=1)
        rows[str(case['lane'])] = raw
    return rows


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.seed = 28101
        self.lab = self.root / str(self.seed)
        (self.lab / 'mods').mkdir(parents=True)
        (self.lab / 'server.properties').write_text(f'level-seed={self.seed}\n')
        self.jar = self.lab / 'mods/nano.jar'
        self.jar.write_bytes(b'test')
        self.original = self.root / 'original.bin'
        self.original.write_bytes(weights(101, 0))
        self.candidate = self.root / 'candidate.bin'
        self.candidate.write_bytes(weights(102, 1))
        self.meta = compare.inputs(self.jar, self.original, self.candidate)

    def test_food_search_work(self):
        samples = [dict(scans=x) for x in (1, 2, 3, 3, 4)]
        result = compare.food_work(dict(seen_tick=2, end_tick=4), samples)
        self.assertEqual(result, dict(discovery_ticks=2, discovery_decisions=2,
                                      after_sighting_ticks=2, after_sighting_decisions=1))
        miss = compare.food_work(dict(seen_tick=None, end_tick=4), samples)
        self.assertEqual(miss['discovery_ticks'], 4)
        self.assertEqual(miss['after_sighting_decisions'], 0)
        with self.assertRaises(ValueError):
            compare.food_work(dict(seen_tick=4, end_tick=3), samples)

    def test_inputs(self):
        for bad in (weights(101, 2), weights(102, 0), weights(102, float('nan')),
                    b'no', weights(102, 2)[:-1] + b'x'):
            self.candidate.write_bytes(bad)
            with self.assertRaises(ValueError):
                compare.inputs(self.jar, self.original, self.candidate)
        for seeds in ([], [0], [1104], [27103], [27104], [38101], [38108], [self.seed, self.seed]):
            with self.assertRaises(ValueError):
                compare.validate_seeds(seeds)
        for suite in compare.SUITES:
            orders = [compare.order(i, suite) for i in range(3)]
            for column in zip(*orders):
                self.assertEqual(set(column), set(compare.ARMS))

    def control(self, arm):
        model = 'candidate' if arm == 'candidate' else 'original'
        version = self.meta['versions'][model]
        stats = dict(compare.EXPECTED, model=f'{version}/planner', floor='sample', predictions='12')
        return dict(weights=self.meta['sha256'][model], before=stats,
                    after=dict(stats, predictions='12' if arm == 'rules' else '15'))

    def test_controls(self):
        for arm, patch in [('rules', dict(predictions='13')), ('rules', dict(predictions='11')),
                           ('candidate', dict(predictions='12')), ('candidate', dict(model='101/planner')),
                           ('original', dict(floor='off')), ('original', dict(failures='1')),
                           ('candidate', dict(rows='1')), ('candidate', dict(workers='1'))]:
            control = self.control(arm)
            control['after'].update(patch)
            with self.assertRaises(ValueError):
                compare.check_control(control, arm, self.meta)
        with self.assertRaises(ValueError):
            compare.check_control(self.control('original'), 'candidate', self.meta)

    def test_food_control(self):
        meta=dict(self.meta, food_search='on')
        control=self.control('original')
        with self.assertRaises(ValueError):
            compare.check_control(control,'original',meta)
        for key in ('before','after'):
            control[key].update(food_search='on', wolf_skills='off')
        control['after']['wolf_skills']='on'
        with self.assertRaises(ValueError):
            compare.check_control(control,'original',meta)
        control['after']['wolf_skills']='off'
        self.assertEqual(compare.check_control(control,'original',meta),3)
        control['after']['food_search']='off'
        with self.assertRaises(ValueError):
            compare.check_control(control,'original',meta)

    def test_pair_controls(self):
        rows = {arm: data(self.seed, True) for arm in compare.ARMS}
        candidate = rows['candidate']
        first = next(iter(candidate))
        candidate[first]['samples'][0]['motion'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'mismatched starts'):
            list(scored_pairs(rows, self.seed, True, compare.ARMS))
        del candidate[first]
        with self.assertRaisesRegex(ValueError, 'lane matrix'):
            list(scored_pairs(rows, self.seed, True, compare.ARMS))
        del rows['candidate']
        with self.assertRaisesRegex(ValueError, 'arm matrix'):
            list(scored_pairs(rows, self.seed, True, compare.ARMS))

    def test_replay_and_tampering(self):
        controls = {}
        for suite in compare.SUITES:
            controls[suite] = {}
            for arm in compare.order(0, suite):
                path = self.lab / f'{suite}-{arm}.json'
                rows = data(self.seed, suite == 'challenge')
                if suite == 'baseline' and arm == 'candidate':
                    rows['0']['samples'][2]['goal'] = 'EXPLORE'
                path.write_text(json.dumps(rows))
                controls[suite][arm] = dict(self.control(arm), observations=compare.digest(path))
        run = dict(seed=self.seed, **self.meta, controls=controls)
        (self.lab / 'run.json').write_text(json.dumps(run))
        result = compare.report(self.root, [self.seed], self.meta)
        self.assertEqual(len(result['pairs']), 34)
        self.assertEqual(set(result['species']), set(SPECIES))
        self.assertEqual(result['species']['villager']['candidate_vs_original']['losses'], 1)
        rest = result['cases']['rest']['villager']
        self.assertEqual(rest['original']['median_tick'], 2)
        self.assertEqual(rest['candidate']['failures'], {'changed_goal': 1})
        self.assertEqual(result['runs'][0]['predictions'], dict(rules=0, original=3, candidate=3))
        self.assertEqual(result['cases']['occluded']['wolf']['count'], 1)
        for row in result['pairs']:
            row['start_sha256']='a'*64
        off=dict(result,food_search_mode='off')
        on=json.loads(json.dumps(dict(result,food_search_mode='on')))
        report=food_report.report(off,on)
        self.assertEqual(report['groups']['other']['original']['attempts'],30)
        self.assertEqual(report['groups']['cow']['original']['losses'],0)
        on['pairs'][0]['start_sha256']='b'*64
        with self.assertRaises(ValueError):
            food_report.report(off,on)
        (self.lab / 'baseline-candidate.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'raw observations'):
            compare.report(self.root, [self.seed], self.meta)
