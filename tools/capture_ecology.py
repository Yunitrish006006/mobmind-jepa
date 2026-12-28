"""Collect one isolated, unforced ecology feeding episode per selected seed.

.venv/bin/python -B tools/capture_ecology.py --jar build/nano.jar --output build/ecology-data
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
from uuid import UUID, NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]

from capture_species import batch, require_line
from ecology_stages import digest, fields, launch, prepare, require, scale
from training import ecology_data


SEEDS = {'train': 630701, 'valid': 630702, 'test': 630703}
TICKS = 95


def layout(split):
    dx = {'train': 0, 'valid': -1, 'test': 1}[split]
    actors = {}
    for x, (code, name) in zip((-24, 0, 24), ecology_data.SOURCES.items(), strict=True):
        uid = uuid5(NAMESPACE_URL, f'mobmind/ecology/{SEEDS[split]}/{name}')
        actors[name] = dict(source=code, uuid=str(uid), center=x, pose=[x+.5, 190, -1.5, -15*dx],
                            hunger=90, fatigue=0, target=[x+dx, 190, 1],
                            food='grass_block' if name == 'sheep' else 'carrots[age=7]')
    return actors


def setup(actors):
    yield 'gamerule minecraft:mob_griefing false'
    for name, actor in actors.items():
        center = actor['center']
        x, y, z = actor['target']
        yield f'fill {center-5} 189 -5 {center+5} 195 5 stone hollow'
        yield f'setblock {x} 195 {z} sea_lantern'
        if name != 'sheep':
            yield f'setblock {x} 189 {z} farmland[moisture=7]'
        # A flush grass block's center would be hidden behind the stone floor.
        yield f'setblock {x} {y} {z} {actor["food"]}'
        uid = ','.join(map(str, struct.unpack('>4i', UUID(actor['uuid']).bytes)))
        px, py, pz, yaw = actor['pose']
        yield (f'summon {name} {px} {py} {pz} {{UUID:[I;{uid}],Age:0,OnGround:1b,'
               f'PersistenceRequired:1b,Rotation:[{yaw}f,0f]}}')
        yield f'execute as {actor["uuid"]} run jepa needs {actor["hunger"]} {actor["fatigue"]}'


def inspect(bench, actors, before=None):
    lines = batch(bench, 'list', 'jepa inspect', 'jepa ecology', 'jepa rebirth')
    require_line(lines, 'There are 0 of a max of')
    require_line(lines, '[JEPA] mode=FULL chance=0% pending=0')
    totals = fields(require_line(lines, '[JEPA] ecology=on '))
    require(int(totals['living']) == len(actors) and
            all(totals[k] == '0' for k in ('births', 'native_births', 'deaths', 'reborn')), totals)
    rows = [fields(line) for line in lines if '[JEPA] id=' in line]
    observed = {r['species']: r for r in rows}
    require(len(rows) == len(actors) and observed.keys() == actors.keys(), rows)
    result = {}
    for name, actor in actors.items():
        r = observed[name]
        require(r['lineage'] == actor['uuid'] and int(r['source_id']) == actor['source']
                and r['manual'] == 'false' and r['life'] == '1' and float(r['hp']) > 0
                and r['hits'] == r['damage'] == '0', r)
        if before is None:
            require(float(r['hunger']) == actor['hunger'] and float(r['fatigue']) == actor['fatigue']
                    and r['decisions'] == r['consumed'] == '0', r)
        else:
            require(r['id'] == before[name]['id'] and r['last_meal'] == 'block'
                    and int(r['consumed']) > 0 and float(r['hunger']) < actor['hunger'], r)
        result[name] = {k: r[k] for k in ('id', 'lineage', 'source_id', 'hunger', 'fatigue',
                                         'consumed', 'last_meal', 'jumps', 'decisions', 'forecasts')}
    return result


def episode(bench, actors):
    bench.query(*setup(actors))
    initial = inspect(bench, actors)
    stats = bench.stats(len(actors))
    require(stats['rows'] == stats['dropped'] == '0', stats)
    origin = bench.game_time()
    require_line(batch(bench, 'jepa collect start'), '[JEPA] collect start ')
    bench.sprint(TICKS - 1)  # One extra tick at the frozen sprint boundary.
    stop = fields(require_line(batch(bench, 'jepa collect stop'), '[JEPA] collect stop '))
    elapsed = bench.game_time() - origin
    require(elapsed == TICKS, f'expected {TICKS} ticks, got {elapsed}')
    final = inspect(bench, actors, initial)
    after = bench.stats(len(actors))
    require(after['model'] == stop['model'] == stats['model']
            and stop['dropped'] == after['dropped'] == after['submitted'] == '0'
            and after['rows'] == stop['rows'], after)
    return dict(ticks=elapsed, actors=actors, initial=initial, final=final, model=after['model'],
                recorder_rows=int(after['rows']), dropped=int(after['dropped']))


def capture(split, jar, output, port, hashes):
    seed = SEEDS[split]
    log = output / f'{split}.log'
    target = output / f'{split}.jep'
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix=f'ecology-{split}-') as temp:
        lab = Path(temp)
        prepare(lab, jar, seed, 'model', port)
        session = launch(lab, log, False, lambda b: episode(b, layout(split)), 'model')
        require(not re.search(r'joined the game|left the game|capture stopped:|\[JEPA\] java\.',
                              log.read_text()), f'connection or recorder failure in {log}')
        for key, file in [('jar', 'mods/nano.jar'), ('model', 'jepa/active.bin'), ('server', 'server.jar')]:
            require(digest(lab / file) == hashes[key], f'{key} changed in {split}')
        recording, = (lab / 'jepa/data').glob('*.jep')
        counts = ecology_data.summarize(recording, seed)
        require(counts['rows'] == session['recorder_rows'], 'disk and recorder row counts disagree')
        sha = digest(recording)
        shutil.copyfile(recording, target)
        require(digest(target) == sha, f'copy mismatch for {target}')
        return dict(**session, **counts, recording=target.name, sha256=sha, log_sha256=digest(log))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=25592)
    parser.add_argument('--splits', nargs='+', choices=SEEDS, default=list(SEEDS))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or len(args.splits) != len(set(args.splits)):
        parser.error('expected a valid port and distinct splits')
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        parser.error('expected an empty output directory')
    (ROOT / 'build').mkdir(exist_ok=True)
    hashes = dict(jar=digest(args.jar), model=digest(scale.SERVER / 'jepa/active.bin'),
                  server=digest(scale.SERVER / 'server.jar'), collector=digest(Path(__file__)),
                  validator=digest(Path(ecology_data.__file__)))
    reports = {}
    for split in args.splits:
        reports[split] = capture(split, args.jar, output, args.port, hashes)
        print(split, reports[split]['rows'], 'rows', flush=True)
    manifest = output / 'manifest.json'
    with manifest.open('x') as handle:
        json.dump(dict(protocol='ecology-feeding-v1', sha256=hashes, port=args.port,
                       splits=reports), handle, indent=2)
        handle.write('\n')
    print(manifest)


if __name__ == '__main__':
    main()
