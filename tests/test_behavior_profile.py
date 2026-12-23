from datetime import datetime
import unittest
from unittest.mock import patch

from tools.behavior_profile import Profile, category, detail, samples, scale, summarize


class BehaviorProfileTest(unittest.TestCase):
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
