from io import StringIO
from types import SimpleNamespace
import unittest

from tools.spatial_species import (BLOCK, COUNT, COUNTERS, MIXED_COUNT, MIXED_GRID, MODES, ROOMS,
                                   SETTINGS, SPECIES, check_scene, decision_delta, inspect,
                                   measurement, summons)


def stats(kind, mode, factor, legacy=False):
    enabled = not legacy or kind in ('cow', 'villager', 'mixed')
    vision = 12 * factor if mode == 'verify' else 0
    push = 36 * factor if enabled and kind != 'bat' else 0
    collision = 35 * factor if enabled else 0
    queries = vision + push + collision
    values = dict(SETTINGS, actors=MIXED_COUNT if kind == 'mixed' else COUNT, model='123/planner',
                  spatial=mode, predictions=16 * factor, spatial_queries=queries,
                  spatial_vision=vision, spatial_push=push, spatial_collision=collision,
                  spatial_indexed=push+collision, spatial_checked=queries if mode == 'verify' else 0,
                  spatial_mismatch=0, spatial_fallback=0, section_hits=queries * 2,
                  section_misses=queries // 2, section_bypass=0, **dict.fromkeys(COUNTERS, 0))
    return {k: str(v) for k, v in values.items()}


def bench(*lines):
    return SimpleNamespace(proc=SimpleNamespace(stdout=iter(lines)), log=StringIO(), send=lambda *cmd: None)


class SpatialSpeciesTest(unittest.TestCase):
    def test_modes_and_legacy_scope(self):
        for kind in (*SPECIES, 'mixed'):
            for mode in MODES:
                for version in ('0.9.1', '0.9.2'):
                    with self.subTest(kind=kind, mode=mode, version=version):
                        before, after = [stats(kind, mode, n, version == '0.9.1') for n in (1, 2)]
                        row = measurement(kind, mode, version, before, after, BLOCK)
                        self.assertEqual(row['delta']['spatial_queries'], int(before['spatial_queries']))
                        self.assertEqual(row['delta']['predictions'], 16)
                        self.assertEqual(row['delta']['spatial_push'], int(before['spatial_push']))

    def test_reject_missing_or_invalid_metrics(self):
        before, after = (stats('cow', 'verify', n) for n in (1, 2))
        for key in after:
            with self.subTest(missing=key), self.assertRaises((KeyError, ValueError)):
                measurement('cow', 'verify', '0.9.2', before,
                            {k: v for k, v in after.items() if k != key}, BLOCK)
        for key, value in dict(actors='35', social='alarm', failures='1', predictions='16',
                               model='123/legacy', spatial_queries='165', spatial='auto',
                               spatial_checked='165', spatial_indexed='141', spatial_mismatch='1',
                               spatial_fallback='1', section_hits=before['section_hits'],
                               section_bypass='1', spatial_push='0', spatial_collision='0').items():
            with self.subTest(invalid=key), self.assertRaises(ValueError):
                measurement('cow', 'verify', '0.9.2', before, dict(after, **{key: value}), BLOCK)
        with self.assertRaises(ValueError):
            measurement('cow', 'verify', '0.9.2', before, after, BLOCK - 1)

    def test_reject_unexpected_bat_push_and_absent_candidate_index(self):
        for mode in MODES:
            for kind, pretend, legacy in [('bat', 'cow', False), ('bat', 'bat', True),
                                          ('wolf', 'wolf', True), ('zombie', 'zombie', True),
                                          ('slime', 'slime', True)]:
                before, after = (stats(pretend, mode, n, legacy) for n in (1, 2))
                with self.subTest(mode=mode, kind=kind, pretend=pretend), self.assertRaises(ValueError):
                    measurement(kind, mode, '0.9.2', before, after, BLOCK)

    def test_actor_identity_and_activity(self):
        cow = '[JEPA] id=1 species=cow decisions=6 memory_mode=off manual=false damage=0'
        wolf = cow.replace('cow', 'wolf').replace('id=1', 'id=2')
        end = '[JEPA] inspect actors=2'
        self.assertEqual(inspect(bench(cow, wolf, end), ['cow', 'wolf'], 1),
                         {'cow': {1: 6}, 'wolf': {2: 6}})
        for bad in (cow, wolf.replace('id=2', 'id=1'), wolf.replace('off', 'places'),
                    wolf.replace('false', 'true'), wolf.replace('damage=0', 'damage=1'), ''):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                inspect(bench(cow, bad, end), ['cow', 'wolf'], 1)
        with self.assertRaises(RuntimeError):
            inspect(bench(cow), ['cow'], 1)
        self.assertEqual(decision_delta({1: 6, 2: 6}, {2: 8, 1: 10})['minimum_actor_decisions'], 2)
        for last in ({1: 7}, {1: 7, 3: 7}, {1: 6, 2: 7}, {1: 7, 2: 5}):
            with self.assertRaises(ValueError):
                decision_delta({1: 6, 2: 6}, last)

    def test_population_and_isolation(self):
        single = [cmd for kind in SPECIES for cmd in summons(kind)]
        mixed = [cmd for kind in SPECIES for cmd in summons(kind, MIXED_GRID, ROOMS[kind])]
        self.assertEqual(len(single), 216)
        self.assertEqual(len(mixed), 600)
        ids = {cmd.split('UUID:')[1].split(']')[0] for cmd in single + mixed}
        self.assertEqual(len(ids), 816)
        mode = '[JEPA] mode=FULL chance=0% pending=0 {} deaths=36'
        self.assertEqual(check_scene(bench('spatial_isolated', mode), ROOMS.values()), 36)
        with self.assertRaises(ValueError):
            check_scene(bench(mode), ROOMS.values())
        with self.assertRaises(ValueError):
            check_scene(bench('spatial_isolated', mode.replace('0%', '30%')), ROOMS.values())


if __name__ == '__main__':
    unittest.main()
