"""Protocol and export integrity checks for the v0.8.2 streambank sessions."""
from pathlib import Path
import tempfile
import unittest

from tools import banks as b


class BanksTest(unittest.TestCase):
    def test_pairs_match_except_for_the_contact_surface(self):
        self.assertEqual(b.SEEDS, (38201, 38202, 38203, 38204))
        self.assertNotIn(b.RESERVED, b.SEEDS)
        identities = set()
        for seed in b.SEEDS:
            for layout in b.LAYOUTS:
                safe, contact = f'{layout}-safe', f'{layout}-contact'
                with self.subTest(seed=seed, layout=layout):
                    safe_plan = b.plan(seed, safe)
                    self.assertEqual(safe_plan, b.plan(seed, contact))
                    self.assertEqual(set(safe_plan), set(b.cap.SOURCES.values()))
                    safe_commands = list(b.spawn(seed, safe))
                    contact_commands = list(b.spawn(seed, contact))
                    self.assertEqual(len(safe_commands), len(contact_commands))
                    changes = [(s, c) for s, c in zip(safe_commands, contact_commands) if s != c]
                    self.assertEqual(len(changes), len(b.cap.SOURCES))
                    for s, c in changes:
                        self.assertRegex(s, r'^fill .* stone$')
                        self.assertEqual(c, s.removesuffix('stone') + 'magma_block')
                    self.assertTrue(all(not command.startswith('damage ') for command in contact_commands))
                    self.assertEqual(sum(command.startswith('summon ') for command in contact_commands), 6)
                    for actor in safe_plan.values():
                        self.assertNotIn(actor['id'], identities)
                        identities.add(actor['id'])
        with self.assertRaises(ValueError):
            b.plan(b.RESERVED, b.SCENES[0])

    def test_reconcile_recording_clock_actors_and_drop_counts(self):
        seed = b.SEEDS[0]
        scene = b.SCENES[1]
        directory = b.DESTINATION.parent
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='test-', dir=directory) as temp:
            path = Path(temp) / f'{scene}.jep'
            self.write_recording(path, seed)
            log = self.log(seed, scene)
            result = b.describe_session(seed, scene, log, path, '123/planner', 0)
            self.assertEqual(result['rows'], 6)
            self.assertEqual(result['sources']['villager']['heat_injuries'], 1)
            self.assertEqual(result['sources']['villager']['damage_events'], 1)
            for old, new in (
                ('The game time is 130', 'The game time is 131'),
                ('rows=6 dropped=0', 'rows=6 dropped=1'),
                ('injuries=1 heat=1', 'injuries=1 heat=0'),
                ('deaths=0', 'deaths=1'),
                ('There are 0 of a max of', 'There are 1 of a max of'),
            ):
                with self.subTest(change=new), self.assertRaises((ValueError, RuntimeError)):
                    b.describe_session(seed, scene, log.replace(old, new), path, '123/planner', 0)
            self.write_recording(path, seed + 1)
            with self.assertRaisesRegex(ValueError, 'expected seed'):
                b.describe_session(seed, scene, log, path, '123/planner', 0)

    def test_require_all_worlds_before_export(self):
        with self.assertRaisesRegex(ValueError, 'all four fixed seeds'):
            b.export({}, b.DESTINATION)

    @staticmethod
    def write_recording(path, seed):
        with path.open('wb') as handle:
            handle.write(b'JEP2')
            for code in b.cap.SOURCES:
                values = [0.0] * 272
                for origin in (0, 144):
                    for ray in range(origin, origin + 120, 8):
                        values[ray + 1] = 1.0
                values[123] = 1.0
                values[267] = .95 if code == 0 else 1.0
                handle.write(b.cap.ROW.pack(code, seed, *values))

    @staticmethod
    def log(seed, scene):
        runtime = 'actors=6 model=123/planner workers=0 submitted=0 failures=0'
        stages = []
        for tick in range(100, 100 + b.TICKS + 1, b.STEP):
            if tick > 100:
                stages.append(f'The game time is {tick}\njepa_capture_stage')
            if tick == 100 + b.TICKS:
                stages.append(f'[JEPA] collect stop {runtime} rows=6 dropped=0\njepa_capture_stage')
            checks = ['There are 0 of a max of 20 players online']
            for name, actor in b.plan(seed, scene).items():
                injury = int(name == 'villager' and tick > 100)
                checks.append(f'[JEPA] id=1 species={name} lineage={actor["id"]} manual=true '
                              f'hp={20 - injury} hunger=0.0 fatigue=0.0 damage={injury} '
                              f'life=1 injuries={injury} heat={injury} falls=0 attacks=0')
            checks.append('[JEPA] mode=TEST chance=0% pending=0 deaths=0 queued=0 reborn=0')
            stages.append('\n'.join(checks) + '\njepa_capture_stage')
            if tick == 100:
                stages.append(f'[JEPA] collect start {runtime} rows=0 dropped=0\njepa_capture_stage')
                stages.append(f'The game time is {tick}\njepa_capture_stage')
        return '\n'.join(stages)


if __name__ == '__main__':
    unittest.main()
