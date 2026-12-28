"""Pin capture IDs and the controlled mixed-herd comparison."""
from collections import Counter
from pathlib import Path
import re
import unittest

from tools import stage_mixed


class StagesTest(unittest.TestCase):
    def test_identity(self):
        source=(Path(__file__).resolve().parents[1]/'src/nano/Species.java').read_text()
        rows=re.findall(r'^    (\w+)\(EntityTypes\.(\w+),(\d+),',source,re.M)
        self.assertTrue(all(key==entity for key,entity,_ in rows))
        ids={int(code):key.lower() for key,_,code in rows}
        self.assertEqual(len(ids),len(rows))
        self.assertNotIn(1,ids)  # player
        self.assertEqual([ids[i] for i in (0,2,3,4,5,6)],['villager','cow','wolf','zombie','slime','bat'])
        self.assertEqual([ids[i] for i in range(7,24)],
                         'sheep pig chicken rabbit fox cat zombie_villager husk frostbite spider '
                         'cave_spider bee parrot frog tadpole turtle axolotl'.split())

        self.assertEqual([ids[i] for i in range(24,49)],
                         'cod salmon tropical_fish pufferfish squid glow_squid dolphin nautilus drowned '
                         'horse donkey mule camel llama goat mooshroom panda armadillo sniffer polar_bear '
                         'ocelot hoglin piglin strider magma_cube'.split())

    def test_matched_founders(self):
        commands=list(stage_mixed.setup())
        summoned=[cmd for cmd in commands if cmd.startswith('summon ')]
        self.assertEqual(len(summoned),16)
        self.assertEqual(len({cmd.split('UUID:')[1].split(']')[0] for cmd in summoned}),16)
        self.assertEqual(commands[-1],'execute as @e[tag=founder] run jepa needs 90 0')
        for i,(name,(center,patches)) in enumerate(stage_mixed.PENS.items()):
            group=summoned[i*4:i*4+4]
            kinds=Counter(c.split()[1] for c in group)
            self.assertEqual(kinds,{'cow':2,'sheep':2} if name.startswith('mixed') else {'cow':4})
            self.assertEqual(patches,9 if name.endswith('rich') else 1)
            offsets=[(float(c.split()[2])-center,float(c.split()[4])) for c in group]
            self.assertEqual(offsets,[(.5,.5),(-.5,.5),(1.5,.5),(.5,1.5)])


class RecordedStagesTest(unittest.TestCase):
    """Reconcile the archived alpha.2 observations without starting Minecraft."""
    folder=Path(__file__).resolve().parents[1]/'docs/benchmarks/v102'

    @classmethod
    def setUpClass(cls):
        import json
        cls.records={p.stem:json.loads(p.read_text()) for p in cls.folder.glob('*.json')}

    def test_one_build(self):
        expected={'controls','shore','grass-10201-rules','mixed-10202-model','mixed-10203-model'}
        expected.update(s+'-10201-model' for s in ('grass','village','night','flight','transitions','nests','mixed'))
        self.assertEqual(set(self.records),expected)
        self.assertTrue(all(r['passed'] for r in self.records.values()))
        self.assertEqual(len({r['jar_sha256'] for r in self.records.values()}),1)
        for name in ('flight-10201-model','transitions-10201-model','nests-10201-model','shore'):
            self.assertTrue(self.records[name]['reloaded'])

    def test_forecast_control(self):
        for mode in ('rules','model'):
            record=self.records[f'grass-10201-{mode}']
            self.assertEqual(bool(record['model_sha256']),mode=='model')
            for group,animals in record['result']['escape'].items():
                self.assertEqual({a['species'] for a in animals},{'rabbit','sheep'})
                for animal in animals:
                    self.assertEqual(animal['goal']=='flee',group=='open')
                    self.assertEqual(int(animal['forecasts'])>0,mode=='model' and group=='open')

    def test_resource_and_population_balance(self):
        for seed in (10201,10202,10203):
            record=self.records[f'mixed-{seed}-model']
            self.assertEqual(record['seed'],seed)
            samples=record['result']['samples']
            for target,sample in zip(stage_mixed.TICKS,samples,strict=True):
                self.assertIn(sample['tick'],range(target,target+3))
                pens=sample['pens']
                self.assertEqual(set(pens),set(stage_mixed.PENS))
                self.assertEqual(sample['living'],16+sample['births'])
                self.assertEqual((sample['deaths'],sample['reborn']),(0,0))
                self.assertEqual(sum(p['consumed'] for p in pens.values()),sample['food_used'])
                self.assertEqual(sum(p['living'] for p in pens.values()),sample['living'])
                for name,pen in pens.items():
                    supply=stage_mixed.PENS[name][1]*12000
                    species=pen['species']
                    self.assertEqual(set(species),set(stage_mixed.HERDS[name]))
                    self.assertEqual(supply+pen['restored'],pen['remaining']+pen['consumed'])
                    self.assertEqual(pen['living'],4+pen['births'])
                    for field in ('living','consumed'):
                        self.assertEqual(sum(group[field] for group in species.values()),pen[field])
            for name,row in record['result']['summary'].items():
                for key,value in samples[-1]['pens'][name].items():
                    self.assertEqual(row[key],value)
