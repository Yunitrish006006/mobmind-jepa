from datetime import datetime
import unittest
from unittest.mock import patch

from tools.behavior_profile import (LATE_TICKS, Profile, category, detail, late_changes,
                                    samples, scale, snapshot, summarize)


class BehaviorProfileTest(unittest.TestCase):
    def test_late_window_skips_every_stage_and_extra_warmup(self):
        profile = Profile(None, None, late_cows=True)
        first = {'1': dict(decisions='17', jumps='0', rest_ticks='4')}
        last = {'1': dict(decisions='29', jumps='3', rest_ticks='44')}
        clock = [0]

        def advance(ticks):
            clock[0] += ticks + 1
            return 42.0

        with patch.object(profile, 'record') as record, \
                patch.object(scale.Bench, 'game_time', side_effect=lambda: clock[0]), \
                patch.object(scale.Bench, 'sprint', side_effect=advance) as sprint, \
                patch.object(profile, 'inspect_cows', side_effect=[(first, {}), (last, {})]), \
                patch.object(profile, 'stats', side_effect=[dict(predictions=5*i, completed=3*i)
                                                          for i in range(scale.REPEATS + 1)]), \
                patch.object(scale, 'worker_delta', return_value={}):
            for _ in (*scale.COUNTS, 1000):
                profile.sprint(scale.WARMUP)
                profile.game_time()
                for _ in range(scale.REPEATS):
                    profile.sprint(scale.BLOCK)
                    profile.game_time()
            record.assert_not_called()
            run, late = profile.late_run()
            self.assertEqual([c.args[0] for c in record.call_args_list], ['JFR.start', 'JFR.stop'])
            self.assertEqual(len(profile.windows), scale.REPEATS)
            self.assertEqual(sprint.call_args_list[-scale.REPEATS-1].args[0], LATE_TICKS)
            self.assertEqual(late['extra_elapsed_ticks'], LATE_TICKS+1)
            self.assertEqual(late['delta'], dict(decisions=12, minimum_decisions=12,
                                                 jumps=3, rest_ticks=40, synchronous_predictions=2*scale.REPEATS))
            self.assertEqual([s['elapsed_ticks'] for s in run['samples']], [scale.BLOCK+1]*scale.REPEATS)

    def test_late_snapshot_population_and_counters(self):
        lines = ['LATE_COWS count=2 off_ground=1 horizontal_collision=1 horizontal_at_wall=1 '
                 'max_cows_in_4x4=2 pairs_in_same_4x4=1',
                 '[JEPA] id=9 species=cow goal=search rays_now=9 hunger=99.5 decisions=8 jumps=1 rest_ticks=10',
                 '[JEPA] id=5 species=cow goal=rest rays_now=9 hunger=97.0 decisions=7 jumps=2 rest_ticks=40']
        rows, metrics = snapshot(lines, 2)
        self.assertEqual(metrics['goals'], {'rest': 1, 'search': 1})
        self.assertEqual(metrics['rays'], {'9': 2})
        self.assertEqual(metrics['hunger_min_pct'], 97)
        self.assertEqual(metrics['horizontal_at_wall'], 1)
        for bad in (lines[:-1], lines[1:], lines+[lines[-1]]):
            with self.assertRaises(RuntimeError):
                snapshot(bad, 2)
        with self.assertRaisesRegex(RuntimeError, 'population changed'):
            late_changes(rows, {'9': rows['9']}, {}, {})
        with self.assertRaisesRegex(RuntimeError, 'decisions'):
            late_changes(rows, rows, {}, {})

    def test_record_only_after_warmup(self):
        profile = Profile(None, None)
        with patch.object(profile, 'record') as record, patch.object(scale.Bench, 'game_time'), \
                patch.object(scale.Bench, 'sprint'):
            profile.sprint(scale.WARMUP)
            record.assert_not_called()
            profile.game_time()
            for _ in range(scale.REPEATS):
                profile.sprint(scale.BLOCK)
                profile.game_time()
            self.assertEqual([c.args[0] for c in record.call_args_list], ['JFR.start', 'JFR.stop'])
            self.assertEqual(len(profile.windows), scale.REPEATS)

    def test_one_detail_per_stack(self):
        method = 'net.minecraft.world.entity.Entity.checkSupportingBlock'
        result = detail([(0, [method, method, 'net.minecraft.world.entity.Entity.move']),
                         (0, [method, 'nano.Vision.read'])])
        self.assertEqual(result['server_samples'], 2)
        self.assertEqual(result['methods'], [dict(group='travel_other', method=method, samples=1, percent=50)])

    def test_exclusive_precedence(self):
        stacks = [
            ['net.minecraft.world.level.pathfinder.WalkNodeEvaluator.getNeighbors',
             'net.minecraft.world.entity.ai.navigation.PathNavigation.moveTo', 'nano.Brain.move'],
            ['nano.Vision$Sight.update', 'nano.Actor.tick'],
            ['nano.FlatFloor.clear', 'net.minecraft.world.entity.Entity.move'],
            ['net.minecraft.server.MinecraftServer.tickServer'],
            [],
        ]
        expected = ['pathfinding', 'perception', 'flat_floor', 'other', 'unknown']
        self.assertEqual(list(map(category, stacks)), expected)
        report = summarize(((0, stack) for stack in stacks), 1)
        self.assertEqual(sum(g['samples'] for g in report['groups']), len(stacks))
        self.assertEqual(report['samples_per_sprint'], [5])
        with self.assertRaises(RuntimeError):
            summarize([(0, stacks[0])], 2)

    def test_shared_primitives_keep_call_site(self):
        for method, group in [('net.minecraft.world.entity.LivingEntity.pushEntities', 'pushing'),
                              ('net.minecraft.world.level.EntityGetter.getEntityCollisions', 'entity_collisions'),
                              ('nano.SpatialCache.query', 'perception')]:
            self.assertEqual(category(['nano.SpatialCache.begin', method]), group)
        report = detail([(0, ['nano.FlatFloor.clear', 'nano.FlatFloor.support'])])
        self.assertEqual(report['methods'][0]['method'], 'nano.FlatFloor.support')

    def test_only_server_thread_during_sprint(self):
        event = '''jdk.ExecutionSample {
  startTime = 12:00:04.123456789 (2026-01-01)
  sampledThread = "Server thread" (javaThreadId = 41)
  state = "STATE_RUNNABLE"
  stackTrace = [
    nano.Vision.read(Level) line: 100
    nano.Actor.tick(Nano) line: 23
  ]
}
'''
        lines = event.replace('00:04', '00:02') + event.replace('Server thread', 'worker') + event
        t = datetime(2026, 1, 1, 12).timestamp()
        self.assertEqual(list(samples(lines.splitlines(), [(t, t+1), (t+4, t+5)])),
                         [(1, ['nano.Vision.read', 'nano.Actor.tick'])])
