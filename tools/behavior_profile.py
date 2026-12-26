"""Profile 500 cows + 500 villagers on the local scale_test arena (JDK 25).

python3 -B tools/behavior_profile.py --jar build/nano.jar --output build/profile.json
python3 -B tools/behavior_profile.py --late-cows --jar build/nano.jar --output build/late.json
Requires a configured server with accepted EULA. Only aggregate data survives.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
import zipfile

if __package__:
    from . import scale_test as scale
else:
    import scale_test as scale


JDK = scale.ROOT / 'tools/jdk/bin'
FLAGS = ('-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2', '-Djepa.floor=auto')
LATE_TICKS = 4800
COUNTERS = ('predictions', 'nav_paths', 'nav_steers', 'path_hits', 'path_misses',
            'floor_attempts', 'floor_hits', 'floor_checked', 'floor_mismatch')
# First matching row wins, walking the entire stack for each row. For example,
# a collision test under a pathfinder belongs to pathfinding, not travel.
RULES = {
    'pathfinding': ('net.minecraft.world.level.pathfinder.', 'nano.PathMemo.',
                    'net.minecraft.world.entity.ai.navigation.PathNavigation.createPath'),
    'navigation': ('net.minecraft.world.entity.ai.navigation.', 'nano.Destination.',
                   'nano.Brain.move', 'nano.LocalSteer.', 'nano.Terrain.'),
    'perception': ('nano.Vision.', 'nano.SpatialCache.query'),
    'village_search': ('nano.Villages.', 'nano.Skills.hasVillage'),
    'goals_skills': ('nano.Skills.', 'nano.Goals.', 'net.minecraft.world.entity.ai.goal.'),
    'inference_planning': ('nano.Inference.', 'nano.Model.', 'nano.Planner.'),
    'flat_floor': ('nano.FlatFloor.',),
    'pushing': ('net.minecraft.world.entity.LivingEntity.pushEntities',
                'net.minecraft.world.entity.Entity.push'),
    'entity_collisions': ('net.minecraft.world.level.EntityGetter.getEntityCollisions',),
    'jepa_other': ('nano.',),
    'block_collisions': ('net.minecraft.world.entity.Entity.collideBoundingBox',),
    'travel_other': ('net.minecraft.world.entity.Entity.move', 'net.minecraft.world.entity.Entity.collide',
                     'net.minecraft.world.entity.LivingEntity.travel'),
    'entity_tick_other': ('net.minecraft.server.level.ServerLevel.tickNonPassenger',),
}


def category(frames):
    # Normalize inner classes for matching while retaining the original leaf.
    names = [name.replace('$', '.') for name in frames]
    for label, prefixes in RULES.items():
        if any(name.startswith(prefixes) for name in names):
            return label
    return 'other' if frames else 'unknown'


# Subdivide only within each owning category. Multiple matching frames in a
# single sample still count once, e.g. a recursive applyEffectsFromBlocks.
DETAIL = {
    'flat_floor': ('nano.FlatFloor.support', 'nano.FlatFloor.skipAir', 'nano.FlatFloor.step'),
    'travel_other': ('net.minecraft.world.entity.Entity.checkSupportingBlock',),
    'entity_tick_other': ('net.minecraft.world.entity.Entity.applyEffectsFromBlocks',),
    'pathfinding': ('net.minecraft.world.level.pathfinder.WalkNodeEvaluator.getNeighbors',),
    'entity_collisions': ('net.minecraft.world.level.Level.getEntities',),
    'pushing': ('net.minecraft.world.level.Level.getEntities',),
    'perception': ('nano.SpatialCache.query', 'net.minecraft.world.level.BlockGetter.clip'),
}


def detail(events):
    counts = Counter()
    total = 0
    for _, frames in events:
        total += 1
        group = category(frames)
        for method in DETAIL.get(group, ()):
            if method in frames:
                counts[group, method] += 1
                break
    if not total:
        raise RuntimeError('No Server thread samples')
    return dict(server_samples=total, scope='Entire JFR including intervals between sprints',
                methods=[dict(group=group, method=method, samples=n, percent=round(n*100/total, 2))
                         for (group, method), n in counts.most_common()])


def samples(lines, windows):
    """Read JDK 25 jfr print --exact locally in the recording JVM's timezone."""
    server = False
    for line in lines:
        if line.startswith('jdk.ExecutionSample {'):
            server, frames, timestamp = False, [], None
        elif line.startswith('  startTime = '):
            clock, date = line.split()[2:]
            timestamp = datetime.fromisoformat(date.strip('()') + 'T' + clock).timestamp()
        elif line.startswith('  sampledThread = "Server thread"'):
            server = True
        elif server and line.startswith('    ') and '(' in line:
            method = line.strip().split('(', 1)[0]
            frames.append(re.sub(r'[./]0x[0-9a-fA-F]+', '', method))
        elif line.startswith('}') and server:
            for i, (start, end) in enumerate(windows):
                if start <= timestamp <= end:
                    yield i, frames
                    break


def summarize(events, count):
    groups = defaultdict(Counter)
    sizes = [0] * count
    for i, frames in events:
        sizes[i] += 1
        groups[category(frames)][frames[0] if frames else 'unknown'] += 1
    if not all(sizes):
        raise RuntimeError(f'Missing active Server thread samples: {sizes}')
    total = sum(sizes)
    for key in ('other', 'unknown'):
        groups.setdefault(key, Counter())
    rows = [dict(category=k, samples=v.total(), percent=round(100*v.total()/total, 2),
                 top_leaf_methods=dict(v.most_common(5))) for k, v in groups.items()]
    return dict(server_samples=total, samples_per_sprint=sizes,
                groups=sorted(rows, key=lambda row: -row['samples']))


def install_late(lab):
    """Add an idle command to this run's private jar. Keep the same mod IDs."""
    source = scale.ROOT / 'tests/late/LateProbe.java'
    target = lab / 'mods/nano.jar'
    original = lab / 'original.jar'
    classes = lab / 'probe-classes'
    cp = f'{scale.ROOT}/build/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*'
    subprocess.run([JDK / 'javac', f'-J-Djava.io.tmpdir={lab}', '--release', '25',
                    '-proc:none', '-cp', cp, '-d', classes, source], check=True)
    target.rename(original)
    entry = 'late/LateProbe.class'
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(target, 'w') as dst:
        if entry in src.namelist():
            raise RuntimeError('Late probe already installed')
        for info in src.infolist():
            data = src.read(info)
            if info.filename == 'fabric.mod.json':
                meta = json.loads(data)
                meta['entrypoints']['server'].append('late.LateProbe')
                data = json.dumps(meta).encode()
            dst.writestr(info, data)
        dst.writestr(zipfile.ZipInfo(entry), (classes / entry).read_bytes())
    return dict(probe_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                wrapped_jar_sha256=hashlib.sha256(target.read_bytes()).hexdigest())


def snapshot(lines, count=1000):
    rows, geometry = {}, {}
    for line in lines:
        if 'LATE_COWS count=' in line:
            geometry = {k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', line.split('LATE_COWS ')[1])}
        if '[JEPA] id=' in line:
            row = dict(re.findall(r'(\w+)=(\S+)', line))
            if row['species'] != 'cow' or row['id'] in rows:
                raise RuntimeError('Unexpected or duplicate animal in late snapshot')
            rows[row['id']] = row
    if len(rows) != count or geometry.get('count') != count:
        raise RuntimeError('Incomplete late cow snapshot')
    metrics = dict(geometry, goals=dict(Counter(r['goal'] for r in rows.values())),
                   rays=dict(Counter(r['rays_now'] for r in rows.values())),
                   hunger_min_pct=min(float(r['hunger']) for r in rows.values()))
    return rows, metrics


def late_changes(start, end, before, after):
    if start.keys() != end.keys():
        raise RuntimeError('Late cow population changed')
    delta = {}
    for key in ('decisions', 'jumps', 'rest_ticks'):
        changes = [int(end[i][key])-int(start[i][key]) for i in start]
        if min(changes) < (1 if key == 'decisions' else 0):
            raise RuntimeError('Invalid late counter: ' + key)
        delta[key] = sum(changes)
        if key == 'decisions':
            delta['minimum_decisions'] = min(changes)
    # Successful completions are counted by both infer.n and inference.completed.
    delta['synchronous_predictions'] = (int(after['predictions']) - int(before['predictions'])
                                        - int(after['completed']) + int(before['completed']))
    if delta['synchronous_predictions'] < 0:
        raise RuntimeError('Invalid synchronous prediction count')
    return delta


class Profile(scale.Bench):
    def __init__(self, proc, log, *, late_cows=False):
        super().__init__(proc, log)
        self.windows = []
        self.preparing = late_cows
        self.measuring = False

    def game_time(self):
        # Bench.run first asks for the game clock after warmup, before timing.
        tick = super().game_time()
        self.measuring = not self.preparing and len(self.windows) < scale.REPEATS
        return tick

    def inspect_cows(self):
        self.send('measure_late_cows', 'jepa inspect', 'say late_snapshot_done')
        lines = []
        for line in self.proc.stdout:
            self.log.write(line)
            if 'late_snapshot_done' in line:
                return snapshot(lines)
            lines.append(line)
        raise RuntimeError('Server exited during late snapshot')

    def late_run(self):
        print('Preparing late cow sample', LATE_TICKS, 'extra ticks', flush=True)
        warm_start = self.game_time()
        self.sprint(LATE_TICKS)
        warm_ticks = self.game_time() - warm_start
        if warm_ticks < LATE_TICKS:
            raise RuntimeError('Late warmup incomplete')
        first, initial = self.inspect_cows()
        before = self.stats(1000)
        self.preparing = False
        tick = self.game_time()
        measured = []
        for _ in range(scale.REPEATS):
            mspt = self.sprint(scale.BLOCK)
            after = self.stats(1000)
            end = self.game_time()
            if end <= tick:
                raise RuntimeError('No late game progress')
            measured.append(dict(mspt=mspt, elapsed_ticks=end-tick, stats=after))
            tick = end
        last, final = self.inspect_cows()
        delta = late_changes(first, last, before, after)
        run = dict(initial_stats=before, samples=measured, minimum_decisions=delta['minimum_decisions'],
                   worker_delta=scale.worker_delta(before, after))
        return run, dict(extra_sprint_ticks=LATE_TICKS, extra_elapsed_ticks=warm_ticks,
                         before=initial, after=final, delta=delta,
                         scope='Frozen snapshots before and after JFR. Collision and occupancy are '
                               'instantaneous counts, jumps count Brain launch requests.')

    def record(self, *options):
        response = subprocess.check_output([JDK / 'jcmd', str(self.proc.pid), *options],
                                           text=True, timeout=30)
        if 'Warning!' in response or 'recording' not in response:
            raise RuntimeError('JFR command failed: ' + response)

    def sprint(self, ticks):
        if not self.measuring:
            return super().sprint(ticks)
        if not self.windows:
            self.record('JFR.start', 'name=behavior', 'settings=none',
                        '+jdk.ExecutionSample#enabled=true', '+jdk.ExecutionSample#period=2ms')
        start = time.time()
        mspt = super().sprint(ticks)
        self.windows.append((start, time.time()))
        if len(self.windows) == scale.REPEATS:
            self.record('JFR.stop', 'name=behavior', 'filename=behavior.jfr')
        return mspt


def profile(lab, jar, *, cows_only=False, late_cows=False):
    cows_only = cows_only or late_cows
    scale.prepare(lab, jar)
    report = dict(counts=[1000], profile='auto', workers=1, memory='off', runs=[])
    if late_cows:
        probe = install_late(lab)
        report['counts'] = [*scale.COUNTS, 1000]
    if cows_only:
        report['social'] = 'off'
    args = [JDK / 'java', *FLAGS, '-jar', 'fabric-server-launch.jar', 'nogui']
    if cows_only:
        args[1:1] = ['-Djepa.social=off', f'-Djava.io.tmpdir={lab}']
    with (lab / 'server.log').open('w') as log, subprocess.Popen(
            args, cwd=lab, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT) as proc:
        bench = Profile(proc, log, late_cows=late_cows)
        try:
            bench.run(report, lab / 'scale.json')
            if late_cows:
                run, late = bench.late_run()
            else:
                run, = report['runs']
        finally:
            if proc.poll() is None:
                bench.send('stop')
                for line in proc.stdout:
                    log.write(line)
        if proc.wait():
            raise RuntimeError('Server exited unsuccessfully')

    before, after = run['initial_stats'], run['samples'][-1]['stats']
    if len(bench.windows) != scale.REPEATS:
        raise RuntimeError('Missing measurement windows')
    counters = {key: int(after[key]) - int(before[key]) for key in COUNTERS}
    for key in ('support_hits', 'support_checked', 'contact_hits', 'contact_checked'):
        if key in before:
            counters[key] = int(after[key]) - int(before[key])
    recording = lab / 'behavior.jfr'
    result = read_jfr(recording, bench.windows)
    result['detail'] = read_jfr(recording)
    original = lab / ('original.jar' if late_cows else 'mods/nano.jar')
    result.update(jar_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256((lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  seed=scale.SEED, cows=1000 if cows_only else 500, villagers=0 if cows_only else 500, players=0, mode='FULL', memory='off',
                  settings=report['effective'], flags=FLAGS, warmup=scale.WARMUP,
                  sprint_ticks=scale.BLOCK, mspt=[s['mspt'] for s in run['samples']],
                  elapsed_ticks=sum(s['elapsed_ticks'] for s in run['samples']),
                  minimum_decisions=run['minimum_decisions'], counters=counters,
                  worker_delta=run['worker_delta'],
                  modes={k: after[k] for k in ('floor', 'spatial', 'navigation', 'search', 'support', 'contact') if k in after},
                  rule_priority=list(RULES),
                  limitations='Flat stone arena, no players. Server thread execution samples at '
                  'requested 2 ms period within sprint command windows. First stack match wins '
                  '(64 frames). Excludes workers and waiting. JFR perturbs timing. '
                  'Shares are diagnostic, not wall time or predicted speedups.')
    if late_cows:
        result['late_cows'] = dict(late, **probe, counts=report['counts'],
                                   warmup_per_stage=scale.WARMUP,
                                   sprint_repeats_per_stage=scale.REPEATS)
    return result


def read_jfr(recording, windows=None):
    cmd = [JDK / 'jfr', 'print', '--exact', '--events', 'jdk.ExecutionSample',
           '--stack-depth', '64', recording]
    with subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE) as reader:
        events = samples(reader.stdout, windows or [(0, float('inf'))])
        result = summarize(events, len(windows)) if windows else detail(events)
        if reader.wait():
            raise RuntimeError('JFR print failed')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cows-only', action='store_true', help='1000 cows, social off')
    parser.add_argument('--late-cows', action='store_true',
                        help='Cumulative cow stages, then 4800 extra ticks before JFR')
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix='profile-') as tmp:
        result = profile(Path(tmp).resolve(), args.jar, cows_only=args.cows_only, late_cows=args.late_cows)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('PASS', result['server_samples'], 'samples', args.output)


if __name__ == '__main__':
    main()
