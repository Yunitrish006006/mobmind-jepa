import unittest
from unittest.mock import patch

from tools import ecology_population as matrix


def subject(lineage, tick, consumed=0, parents=('none', 'none')):
    return dict(lineage=lineage, parent_a=parents[0], parent_b=parents[1],
                age_ticks=0 if parents[0] == 'none' else -24000, life='1', species='cow',
                decisions=tick//10, hunger=90, fatigue=0, nutrition=0, consumed=consumed)


def fixture(tick):
    pens = {}
    for name, (_, patches) in matrix.PENS.items():
        stock = dict(patches=patches, capacity=patches*12000, remaining=patches*12000)
        cows = [subject(name+str(i), tick) for i in range(4)]
        pens[name] = stock, cows
    totals = dict(living=12, births=0, deaths=0, reborn=0, food_used=0)
    if tick:
        rich, parents = pens['abundant']
        for cow in parents:
            cow['consumed'] = 9000
        rich['remaining'] -= 36000 - min(36000, (tick-100)*15)
        if tick >= 200:
            parents.append(subject('child', tick, parents=('abundant0', 'abundant1')))
            parents[-1]['age_ticks'] = min(0, tick-200-24000)
            totals.update(living=13, births=1)
        shared, animals = pens['shared']
        # A drained patch regrows, then is consumed again midway through.
        animals[0]['consumed'] = 12000
        animals[1]['consumed'] = 12000 if tick >= 3600 else 0
        shared['remaining'] = min(12000, (tick-(3600 if tick >= 3600 else 100))*5)
        totals['food_used'] = 48000 + animals[1]['consumed']
    return totals, pens


class PopulationTest(unittest.TestCase):
    def setUp(self):
        self.history = {name: {} for name in matrix.PENS}
        self.start = matrix.measure(0, *fixture(0), self.history, None)

    def test_accounting(self):
        samples = [self.start]
        for tick in matrix.TICKS[1:]:
            samples.append(matrix.measure(tick, *fixture(tick), self.history, samples[-1]))
        summary = matrix.summarize(samples)
        matrix.verify(summary)
        self.assertEqual(summary['abundant']['births'], 1)
        self.assertEqual(summary['shared']['restored'], 24000)
        self.assertTrue(summary['bare']['stable'])
        self.assertEqual(summary['abundant']['mature_offspring'], 1)
        samples[-1]['pens']['abundant'].update(living=13)
        self.assertTrue(matrix.summarize(samples)['abundant']['boom'])
        samples[-1]['pens']['abundant'].update(living=0, deaths=5)
        self.assertTrue(matrix.summarize(samples)['abundant']['extinct'])
        samples[-1]['pens']['abundant'].update(living=5, deaths=0)
        # Three births need six adult parents before the first cooldown ends.
        samples[3]['pens']['abundant'].update(living=7, births=3)
        invalid = matrix.summarize(samples)
        self.assertTrue(invalid['abundant']['boom'])
        with self.assertRaises(ValueError):
            matrix.verify(invalid)
        summary['shared']['recovered'] = False
        with self.assertRaises(ValueError):
            matrix.verify(summary)

    def test_mixed_lineages(self):
        allowed = {name: ('cow', 'sheep') for name in matrix.PENS}
        def mixed(tick):
            total, pens = fixture(tick)
            pens['abundant'][1][1]['species'] = 'sheep'
            return total, pens
        history = {name: {} for name in matrix.PENS}
        start = matrix.measure(0, *mixed(0), history, None, species=allowed)
        with self.assertRaisesRegex(ValueError, 'cross-species birth'):
            matrix.measure(200, *mixed(200), history, start, species=allowed)
        with self.assertRaisesRegex(ValueError, 'inactive or reset'):
            matrix.measure(100, *fixture(100), history, start, species=allowed)

    def test_mixed_cap(self):
        samples = []
        for t in matrix.TICKS:
            row = dict(living=14, births=10 if t>=matrix.MATURITY else 0,
                       species={'cow':dict(living=8), 'sheep':dict(living=6)}, remaining=30)
            samples.append(dict(tick=t, pens={'herd':row}))
        layout = {'herd':(0,1)}
        self.assertFalse(matrix.summarize(samples, layout)['herd']['boom'])
        samples[-1]['pens']['herd']['species']['sheep']['living'] = 13
        self.assertTrue(matrix.summarize(samples, layout)['herd']['boom'])

    def test_missing_or_reborn(self):
        for field in ('living', 'births', 'deaths', 'reborn', 'food_used'):
            totals, pens = fixture(100)
            totals[field] += 1
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'unreconciled|reborn'):
                history = {name: dict(cows) for name, cows in self.history.items()}
                matrix.measure(100, totals, pens, history, self.start)

    def test_death_retains_consumption(self):
        before = matrix.measure(100, *fixture(100), self.history, self.start)
        totals, pens = fixture(200)
        pens['shared'][1].pop(0)
        totals.update(living=12, deaths=1)
        after = matrix.measure(200, totals, pens, self.history, before)
        shared = after['pens']['shared']
        self.assertEqual((shared['living'], shared['deaths'], shared['consumed']), (3, 1, 12000))

    def test_impossible_recovery(self):
        totals, pens = fixture(100)
        pens['shared'][0]['remaining'] = 501
        with self.assertRaisesRegex(ValueError, 'impossible regrowth'):
            matrix.measure(100, totals, pens, self.history, self.start)

    def test_wrong_parent(self):
        totals, pens = fixture(200)
        pens['abundant'][1][-1]['parent_a'] = 'bare1'
        with self.assertRaisesRegex(ValueError, 'unexpected newcomer'):
            matrix.measure(200, totals, pens, self.history, self.start)

    def test_environment(self):
        setup = list(matrix.setup(matrix.SEEDS[0]))
        self.assertEqual(sum('summon cow' in line and 'Age:0' in line for line in setup), 12)
        self.assertEqual(sum('jepa needs 90 0' in line for line in setup), 1)
        self.assertEqual(len(set(matrix.SEEDS)), 3)
        self.assertGreaterEqual(matrix.TICKS[-1], 7200)
        bench = matrix.Matrix(None, None)
        with patch.object(bench, 'query', side_effect=[
                ['stock=cow patches=9 remaining=96000 capacity=108000', 'id=1 lineage=A consumed=12000'],
                ['stock=cow patches=1 remaining=12000 capacity=12000'],
                ['stock=cow patches=0 remaining=0 capacity=0'],
                ['ecology=on births=0 deaths=0 reborn=0 food_used=12000 living=1']]) as query:
            totals, pens = bench.census()
        self.assertEqual(totals['food_used'], '12000')
        self.assertEqual(pens['abundant'][1][0]['lineage'], 'A')
        commands = [cmd for call in query.call_args_list for cmd in call.args]
        self.assertTrue(all('jepa ecology' in c or c.endswith('run jepa inspect') for c in commands))
