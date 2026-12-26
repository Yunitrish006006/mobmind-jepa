"""Two ordinary cows on a loopback-only disposable Fabric server, two restarts."""
from contextlib import contextmanager
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile
from uuid import UUID

import scale_test as scale

ROOT = scale.ROOT
LAB = ROOT/'build/life09'
JAR = ROOT/'build/delivery090/nano.jar'
OUTPUT = ROOT/'docs/benchmarks/v090/life.json'
PORT = 25595
PAIR = ('subject', 'peer')


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summon(tag, index):
    return (f'summon cow {index*2-1.5} 190 0.5 '
            f'{{UUID:[I;{scale.SEED},{index},0,{index*611957}],'
            f'PersistenceRequired:1b,Tags:["{tag}"]}}')


def face():
    for tag, x, yaw in [('subject', .5, -90), ('peer', 2.5, 90)]:
        yield f'tp @e[tag={tag}] {x} 190 0.5 {yaw} 0'


class Life(scale.Bench):
    def replies(self, *commands):
        self.send(*commands, 'say life_stage')
        lines = []
        for line in self.proc.stdout:
            self.log.write(line)
            if 'life_stage' in line:
                return lines
            lines.append(line)
        raise RuntimeError('Unexpected exit')

    def inspect(self, tag):
        selector = f'@e[type=cow,tag={tag},limit=1]'
        lines = self.replies(f'data get entity {selector} UUID',
                             f'execute as {selector} at @s run jepa inspect')
        return self.parse(''.join(lines))

    @staticmethod
    def parse(raw):
        parts = re.search(r'\[I; ([-0-9, ]+)\]', raw)
        require(parts and raw.count('[JEPA] id=') == 1, raw)
        ident = UUID(bytes=b''.join(int(x).to_bytes(4, 'big', signed=True)
                                   for x in parts[1].split(',')))
        info = dict(re.findall(r'(\w+)=(\S+)', raw.split('[JEPA] id=')[1]))
        require(info['alerts'] == '0' and info['alert_id'] == '-1', info)
        require(info['species'] == 'cow' and info['social'] == 'alarm'
                and info['memory_mode'] == 'off' and info['goal'] != 'flee'
                and float(info['hunger']) < 15 and int(info['damage']) == 0, info)
        return dict(uuid=str(ident), lineage=info['lineage'], life=int(info['life']),
                    ties=int(info['ties']), strength=int(info['strength']),
                    hunger=float(info['hunger']), decisions=int(info['decisions']))

    def pair(self):
        self.stats(2)
        return {tag: self.inspect(tag) for tag in PAIR}

    def advance(self, ticks):
        self.batch(*face())
        self.sprint(ticks)

    def queue(self, expected):
        lines = self.replies('jepa rebirth')
        require(any('chance=100% pending='+expected in line for line in lines), lines)


@contextmanager
def server(world, phase):
    args = [str(ROOT/'tools/jdk/bin/java'), '-XX:TieredStopAtLevel=1', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2',
            '-Djepa.social=alarm', '-Djava.io.tmpdir='+str(world),
            '-jar', 'fabric-server-launch.jar', 'nogui']
    with (world/f'{phase}.log').open('w', buffering=1) as log:
        proc = subprocess.Popen(args, cwd=world, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env=dict(os.environ, TMPDIR=str(world)))
        bench = Life(proc, log)
        try:
            bench.wait('Done (')
            bench.batch('gamerule minecraft:spawn_mobs false', 'forceload add -16 -16 31 31')
            if phase == 'reunion':
                bench.batch('tick freeze')
            for _ in range(50):
                bench.sprint(5 if phase == 'reunion' else 100)
                if any('ready_pair' in line for line in bench.replies(
                        'execute if loaded 0 190 0 if loaded 12 190 0 run say ready_pair')):
                    break
            else:
                raise RuntimeError('Chunks unavailable')
            bench.batch('tick freeze', 'time set noon', 'jepa performance full', 'jepa memory off')
            bench.expected = dict(profile='FULL', social='alarm')
            yield bench
        finally:
            if proc.poll() is None:
                try:
                    bench.send('stop')
                except BrokenPipeError:
                    pass
                for line in proc.stdout:
                    log.write(line)
            require(proc.wait() == 0, log.name)


def run(world, report):
    with server(world, 'before') as bench:
        bench.batch('kill @e[type=!player]', 'jepa rebirth chance 0',
                    'fill -12 189 -12 14 189 12 stone',
                    'fill -12 190 -12 14 194 12 glass hollow',
                    'fill -11 190 -11 13 193 11 air')
        bench.stats(0)
        bench.batch(summon('subject', 1), summon('peer', 2))
        for attempt in range(1, 41):
            bench.advance(5)
            before = bench.pair()
            if all(cow['ties'] == 1 and cow['strength'] >= 3 for cow in before.values()):
                break
        else:
            raise RuntimeError(before)
        report.update(before_restart=before, encounter_rounds=attempt)
        bench.batch('tp @e[tag=subject] 10.5 190 0.5 -90 0', 'save-all flush')

    with server(world, 'after') as bench:
        restored = bench.pair()
        report['after_restart'] = restored
        bench.batch('jepa rebirth chance 100', 'kill @e[tag=subject]')
        bench.queue('1 {cow=1}')
        bench.batch(summon('subject', 3))
        bench.queue('0')
        reborn = bench.pair()
        report['after_rebirth'] = reborn
        meetings = []
        for _ in range(4):
            bench.advance(4)
            meetings.append(bench.pair())
        record_contact(report, meetings)

    continue_life(world, report)


def continue_life(world, report):
    # Reopen a private copy so the short contact window can be inspected again.
    copy = Path(tempfile.mkdtemp(dir=LAB))/'reunion'
    shutil.copytree(world, copy)
    require(digest(copy/'mods/nano.jar') == report['jar_sha256'], 'JAR changed')
    require(digest(copy/'jepa/active.bin') == report['model_sha256'], 'model changed')
    print('Reunion lab', copy, flush=True)
    with server(copy, 'reunion') as bench:
        stages = [bench.pair()]
        for _ in range(60):
            bench.advance(5)
            stages.append(bench.pair())
            if stages[-1]['subject']['strength'] >= 3:
                break
        report['reunion'] = reunion_samples(stages)


def reunion_samples(stages):
    samples = []
    for index, pair in enumerate(stages):
        if not samples or pair['subject']['strength'] != samples[-1]['subject']['strength']:
            samples.append(dict(ticks=index*5, **pair))
    return samples


def record_contact(report, meetings):
    report['contact_rounds'] = len(meetings)
    report['first_contact'] = next(pair for pair in meetings if pair['peer']['ties'] == 2)
    report['contact_samples'] = [
        dict(ticks=index*4, peer_ties=pair['peer']['ties'], peer_strength=pair['peer']['strength'],
             subject_ties=pair['subject']['ties'], subject_strength=pair['subject']['strength'])
        for index, pair in enumerate(meetings, start=1)]


def check_lives(report):
    before = report['before_restart']
    restored = report['after_restart']
    reborn = report['after_rebirth']
    meeting = report['first_contact']
    checks = {}
    checks['same_bodies'] = all(
        restored[tag]['uuid'] == before[tag]['uuid'] == restored[tag]['lineage']
        and restored[tag]['life'] == before[tag]['life'] == 1 for tag in PAIR)
    checks['restored_contacts'] = all(
        restored[tag]['ties'] == 1 and restored[tag]['strength'] == before[tag]['strength']
        for tag in PAIR)
    for tag in PAIR:
        require(before[tag]['strength'] >= 3 and before[tag]['ties'] == 1, before)
        for stage in (before, restored, reborn, meeting):
            cow = stage[tag]
            require(0 <= cow['hunger'] < 15 and cow['decisions'] >= 0, cow)
    peer = restored['peer']
    for stage in (reborn, meeting):
        require(all(stage['peer'][key] == peer[key]
                    for key in ('uuid', 'lineage', 'life', 'strength')), stage)
    require(reborn['peer']['ties'] == 1, reborn)
    new = reborn['subject']
    old = restored['subject']
    checks['successor'] = (
        new['uuid'] != old['uuid'] and new['lineage'] == old['lineage']
        and new['life'] == old['life']+1
        and all(new[key] == meeting['subject'][key] for key in ('uuid', 'lineage', 'life')))
    checks['empty_contacts'] = new['ties'] == new['strength'] == 0
    samples = report['contact_samples']
    require([sample['ticks'] for sample in samples] == [4, 8, 12, 16], samples)
    first = next(sample for sample in samples if sample['peer_ties'] == 2)
    checks['distinct_peer_contact'] = (
        meeting['peer']['ties'] == 2
        and meeting['peer']['decisions'] > reborn['peer']['decisions']
        and meeting['subject']['ties'] == first['subject_ties']
        and meeting['subject']['strength'] == first['subject_strength']
        and all(sample['peer_ties'] in (1, 2) and sample['peer_strength'] == peer['strength']
                and 0 <= sample['subject_ties'] == sample['subject_strength'] <= 1
                for sample in samples))
    checkpoints = report['reunion']
    require(len(checkpoints) in (3, 4), checkpoints)
    ticks = [pair['ticks'] for pair in checkpoints]
    require(ticks[0] == 0 and ticks == sorted(set(ticks))
            and all(t % 5 == 0 and 0 <= t <= 300 for t in ticks), ticks)
    for pair in checkpoints:
        for tag in PAIR:
            require(all(pair[tag][key] == reborn[tag][key]
                        for key in ('uuid', 'lineage', 'life')), pair)
    scores = [pair['subject']['strength'] for pair in checkpoints]
    checks['learned_again'] = (
        scores in ([0, 1, 2, 3], [1, 2, 3])
        and all(pair['subject']['ties'] == int(pair['subject']['strength'] > 0)
                and pair['peer']['ties'] == 2 for pair in checkpoints)
        and checkpoints[-1]['peer']['strength'] >= 3)
    require(all(checks.values()), checks)
    return checks


def verify(report, jar_sha, model_sha):
    expected = dict(version='0.9.0', jar_sha256=jar_sha, model_sha256=model_sha,
                    mode='FULL', profile='FULL', social='alarm', memory='off',
                    seed=scale.SEED, players=0, rebirth_chance=100, passed=True)
    for key, value in expected.items():
        require(report[key] == value, key)
    require(1 <= report['encounter_rounds'] <= 40 and report['contact_rounds'] == 4, 'rounds')
    require(report['checks'] == check_lives(report), report['checks'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=JAR)
    args = parser.parse_args()
    LAB.mkdir(parents=True, exist_ok=True)
    scale.PORT = PORT
    world = Path(tempfile.mkdtemp(dir=LAB))
    print('Lab', world, flush=True)
    scale.prepare(world, args.jar)
    report = metadata(world)
    run(world, report)
    write_report(report, args.jar)


def metadata(world):
    with zipfile.ZipFile(world/'mods/nano.jar') as archive:
        version = json.loads(archive.read('fabric.mod.json'))['version']
    report = dict(version=version, jar_sha256=digest(world/'mods/nano.jar'),
                  model_sha256=digest(world/'jepa/active.bin'), mode='FULL', profile='FULL',
                  social='alarm', memory='off', seed=scale.SEED, players=0,
                  scene='two cows, peaceful, no natural spawns, face to face at 2 blocks',
                  rebirth_chance=100)
    return report


def write_report(report, jar):
    report['checks'] = check_lives(report)
    report['passed'] = True
    verify(report, digest(jar), digest(scale.SERVER/'jepa/active.bin'))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2)+'\n')
    print('PASS', OUTPUT)


if __name__ == '__main__':
    main()
