"""Protocol invariants and reconciliation of delayed native injuries."""
from pathlib import Path
import tempfile
import unittest

from tools import exposure as e


class ExposureTest(unittest.TestCase):
    def test_all_worlds_have_unique_pairs_and_identical_starts(self):
        self.assertEqual(e.SEEDS, (38301, 38302, 38303, 38304, 38321, 38322, 38323, 38324))
        self.assertEqual(e.RESERVED, [38305, 38325])
        self.assertTrue(set(e.RESERVED).isdisjoint(e.SEEDS))
        self.assertEqual(len(e.SCENES), 2 * len(e.banks.LAYOUTS) * e.REPEATS)
        seen = set()
        for seed in e.SEEDS:
            for safe, contact in zip(e.SCENES[::2], e.SCENES[1::2]):
                self.assertEqual(safe.replace('-safe', '-contact'), contact)
                self.assertEqual(e.onset(seed, safe), e.onset(seed, contact))
                self.assertTrue(35 <= e.onset(seed, contact) <= 45)
                setup = list(e.spawn(seed, safe))
                self.assertEqual(setup, list(e.spawn(seed, contact)))
                self.assertFalse(any('magma' in line or line.startswith('damage ') for line in setup))
                actors = e.setup(seed, contact)
                self.assertTrue(seen.isdisjoint(a['id'] for a in actors.values()))
                seen.update(a['id'] for a in actors.values())
                patches = list(e.expose(seed, contact, actors))
                self.assertEqual(len(patches), len(actors))
                for line in patches:
                    self.assertRegex(line, r'^fill .* magma_block replace stone$')
        with self.assertRaises(ValueError):
            e.setup(e.RESERVED[0], e.SCENES[0])

    def test_central_run_in_retains_dry_exits(self):
        for seed in e.SEEDS:
            for scene in e.SCENES[1::2]:
                actors = e.setup(seed, scene)
                commands = list(e.spawn(seed, scene))
                summons = [c for c in commands if c.startswith('summon ')]
                self.assertEqual(len(summons), len(actors))
                central = e.cohort(seed) == 'central'
                for actor, summon in zip(actors.values(), summons):
                    origin = int(float(summon.split()[4]) - .5)
                    offset = actor['direction'] * (origin - actor['z'])
                    self.assertIn(offset, (-2, -1, 0) if central else (-7, -6, -5))
                if central:
                    self.assertEqual(e.duration(seed), 38)
                    self.assertLessEqual(e.onset(seed, scene), 39)
                    for actor, patch in zip(actors.values(), e.expose(seed, scene, actors)):
                        x, z = actor['x'], actor['z']
                        self.assertEqual(patch, f'fill {x-7} 299 {z-7} {x+7} 299 {z+7} magma_block replace stone')
                else:
                    self.assertEqual(e.duration(seed), 28)

    def test_clock_and_native_injuries(self):
        seed, scene = e.SEEDS[0], e.SCENES[1]
        runtime = 'actors=6 model=1/planner workers=0 submitted=0 failures=0 dropped=0'
        times = [100, 100 + e.onset(seed, scene), 100 + e.onset(seed, scene) + e.duration(seed)]
        stages = []
        for i, now in enumerate(times):
            if i == 2:
                stages.append('Successfully filled 90 blocks\n' * 6 + f'The game time is {times[1]}')
                stages.append(f'[JEPA] collect stop {runtime} rows=6')
            checks = [f'The game time is {now}', 'There are 0 of a max of 20 players online']
            for name, actor in e.setup(seed, scene).items():
                injury = int(i == 2 and name == 'villager')
                checks.append(f'[JEPA] id=1 species={name} lineage={actor["id"]} manual=true '
                              f'hp={20 - injury} hunger=0.0 fatigue=0.0 damage={injury} '
                              f'life=1 injuries={injury} heat={injury} falls=0 attacks=0')
            checks.append('[JEPA] mode=TEST chance=0% pending=0 deaths=0 queued=0 reborn=0')
            stages.append('\n'.join(checks))
            if not i:
                stages.append(f'[JEPA] collect start {runtime} rows=0')
        log = '\njepa_capture_stage\n'.join(stages)
        e.ROOT.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=e.ROOT) as temp:
            path = Path(temp) / 'recording.jep'
            row = [0.] * 272
            for origin in (0, 144):
                for ray in range(origin, origin + 120, 8):
                    row[ray + 1] = 1
            path.write_bytes(b'JEP2' + b''.join(e.cap.ROW.pack(code, seed, *row) for code in e.cap.SOURCES))
            result = e.describe_session(seed, scene, log, path, '1/planner', 0)
            self.assertEqual(result['sources']['villager']['unlabelled_heat'], 1)
            for old, new in (('is 135', 'is 136'), ('heat=1', 'heat=0'), ('life=1', 'life=2'),
                             ('deaths=0', 'deaths=1'), ('rows=6', 'rows=5'), ('dropped=0', 'dropped=1'),
                             ('Successfully filled', 'Failed')):
                with self.subTest(change=new), self.assertRaises(ValueError):
                    e.describe_session(seed, scene, log.replace(old, new, 1), path, '1/planner', 0)
            with self.assertRaises(ValueError):
                e.describe_session(seed, scene.replace('contact', 'safe'), log, path, '1/planner', 0)
            path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaisesRegex(ValueError, 'truncated'):
                e.describe_session(seed, scene, log, path, '1/planner', 0)
