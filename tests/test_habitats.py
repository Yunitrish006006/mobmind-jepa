from pathlib import Path
import copy
import tempfile
import unittest
import torch
from tools import habitats as h, habitat_export as export
from training import habitats as train


class HabitatsTest(unittest.TestCase):
    def test_seed_ownership_and_intervention(self):
        self.assertNotIn(h.RESERVED,h.SEEDS)
        self.assertEqual(len(set(h.SEEDS)),7)
        ids=set()
        for seed in h.SEEDS:
            plan=h.plan(seed,'meadow-hazard')
            self.assertEqual(plan,h.plan(seed,'meadow-pulse'))
            self.assertEqual(len(plan),6)
            ids.update(a['id'] for a in plan.values())
            for scene in h.SCENES:
                commands=[cmd for t in range(h.STEP,h.TICKS+1,h.STEP)
                          for cmd in h.intervene(seed,scene,t)]
                if scene.endswith('-pulse'):
                    self.assertEqual(sum(c.startswith('damage ') for c in commands),42)
                elif scene.endswith('-hazard'):
                    self.assertTrue(all(c.startswith('fill ') for c in commands))
                    self.assertEqual(sum(c.endswith('magma_block') for c in commands),6)
                else:
                    self.assertEqual(commands,[])
                if scene=='wild':
                    self.assertEqual(sum('positioned over motion_blocking' in c
                                         for c in h.spawn(seed,scene)),6)
        self.assertEqual(len(ids),42)
        with self.assertRaises(ValueError):
            h.plan(h.RESERVED,'wild')

    def test_no_crossing_world_or_intervention(self):
        series={}
        for seed in h.SPLITS['train']:
            for scene in h.SCENES:
                rows=torch.zeros(6,272)
                rows[:,128]=seed
                series['cow',(seed,scene)]=rows
        for kind,n in [('all',24),('unforced',12),('hazard',6),('pulse',6)]:
            seq=train.groups(series,'cow','meadow',kind,5)
            self.assertEqual(len(seq),n)
            self.assertTrue(torch.all(seq[:,:,128]==seq[:,0:1,128]))

    def test_reject_wrong_split_or_session(self):
        sessions=[dict(scene=k,rows=1) for k in h.SCENES]
        worlds=[dict(seed=s,runtime={'jepa/active.bin':'abc'},players=0,dropped=0,
                     rows=len(sessions),sessions=sessions) for s in h.SEEDS]
        meta=dict(splits=h.SPLITS,reserved=h.RESERVED,settings=h.old.SETTINGS,ticks=h.TICKS,
                  scenes=h.SCENES,collector=export.source_hash(),worlds=worlds)
        train.check_manifest(meta,'abc')
        for change in (dict(players=1),dict(seed=38108),dict(dropped=1),dict(rows=0),
                       dict(sessions=sessions[:-1]),dict(runtime={'jepa/active.bin':'wrong'})):
            altered=copy.deepcopy(meta)
            altered['worlds'][0].update(change)
            with self.assertRaises(ValueError):
                train.check_manifest(altered,'abc')

    def test_wild_loss_requires_death_evidence(self):
        seed=h.SEEDS[-1]
        lines=['There are 0 of a max of 20 players online']
        lines.extend(f'[JEPA] id=1 species={name} lineage={a["id"]} manual=true hp=1'
                     for name,a in h.plan(seed,'wild').items() if name!='wolf')
        evidence='[JEPA] mode=TEST chance=0% pending=0 {} deaths=1 queued=0 reborn=0'
        self.assertEqual(h.check([*lines,evidence],seed,'wild',False), ['wolf'])
        for scene,initial,extra in [('wild',False,[]),('wild',True,[evidence]),
                                     ('wild',False,[evidence.replace('deaths=1','deaths=2')]),
                                     ('meadow-food',False,[evidence]),('wild',False,[evidence,lines[-1]])]:
            with self.assertRaises(ValueError):
                h.check(lines+extra,seed,scene,initial)

    def test_require_all_seven_and_npc_only(self):
        with self.assertRaises(ValueError):
            export.verify({})
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'wild.jep'
            for source in (1,7):
                path.write_bytes(b'JEP2'+h.cap.ROW.pack(source,h.SEEDS[0],*([0]*272)))
                with self.assertRaises(ValueError):
                    export.recording(path,h.SEEDS[0],'wild')
