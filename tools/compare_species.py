"""Replay both v0.7.8 behavior suites with rules, original and candidate NAN2 weights.

python3 -B tools/compare_species.py --candidate build/candidate.bin --output build/behavior.json
Use --report build/comparison-... to re-score the raw observations without a server.
Only the disposable server's model is reloaded. No training, approval or deployment.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
from statistics import median
import struct
import tempfile
import zlib

import behavior_benchmark as bench
from behavior_benchmark import ROOT, require
from species_dataset import RESERVED, SEEDS
import habitats

ARMS = ('rules', 'original', 'candidate')
SUITES = ('baseline', 'challenge')
ACTIVE = ROOT / 'server/jepa/active.bin'
# The six distributed villager sessions plus the v0.7.10 recording worlds.
RECORDED = {1101, 1103, 1104, 1105, 1106, 1107, RESERVED, *SEEDS.values(), habitats.RESERVED, *habitats.SEEDS}
EXPECTED = dict(profile='FULL', workers='0', navigation='off', spatial='off', search='off',
                failures='0', rows='0', dropped='0', submitted='0', floor_mismatch='0')


def validate_seeds(seeds):
    require(seeds and len(set(seeds)) == len(seeds) and all(0 < s < 2**63-32 for s in seeds),
            'expected distinct positive world seeds')
    require(not RECORDED.intersection(seeds), 'world already used for recording or reserved')
    require(not (set(range(38201,38206)) | set(range(38301,38306)) | set(range(38321,38326))).intersection(seeds),
            'reserved survival worlds')


def suites(meta):
    return (*SUITES, 'probes') if 'hunt_search' in meta else SUITES


def order(index, suite):
    offset = index % len(ARMS)
    arms = ARMS[offset:] + ARMS[:offset]
    return arms if suite == 'baseline' else arms[::-1]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs(jar, original, candidate):
    versions = {}
    hashes = dict(jar=digest(jar))
    payloads = set()
    for arm, path in [('original', original), ('candidate', candidate)]:
        data = path.read_bytes()
        require(len(data) == 62488 and data[:4] == b'NAN2', f'invalid NAN2 {arm}')
        version, crc = struct.unpack('>qI', data[4:16])
        require(zlib.crc32(data[16:]) == crc and
                all(abs(w) <= 100 for w, in struct.iter_unpack('>f', data[16:])),
                f'invalid weights for {arm}')
        versions[arm] = version
        hashes[arm] = sha256(data).hexdigest()
        payloads.add(data[16:])
    require(len(payloads) == len(set(versions.values())) == 2, 'expected distinct weights and versions')
    return dict(versions=versions, sha256=hashes)


def check_control(control, arm, meta):
    model = 'candidate' if arm == 'candidate' else 'original'
    require(control['weights'] == meta['sha256'][model], 'incorrect loaded weights')
    for stage in ('before', 'after'):
        stats = control[stage]
        if 'food_search' in meta:
            require(stats.get('wolf_skills')=='off','wolf trials must be isolated')
            require(meta['food_search'] in ('on', 'off') and stats.get('food_search') == meta['food_search'],
                    'food search setting changed')
        if 'hunt_search' in meta:
            require(meta.get('food_search')=='off' and meta['hunt_search'] in ('off','on')
                    and stats.get('hunt_search')==meta['hunt_search'], 'hunt search setting changed')
        require(stats['model'] == str(meta['versions'][model]) + '/planner', 'wrong active planner')
        require(all(stats[k] == v for k, v in EXPECTED.items()), 'invalid runtime settings')
        require(stats['floor'] == control['before']['floor'] in ('off', 'on', 'sample', 'verify'),
                'floor mode changed')
    start = int(control['before']['predictions'])
    count = int(control['after']['predictions']) - start
    require(start >= 0 and (count > 0 if arm != 'rules' else count == 0), 'invalid prediction count')
    return count


def collect(root, jar, seed, port, index, meta):
    controls = {}
    with bench.world(root, jar, seed, port, meta.get('food_search'), meta.get('hunt_search')) as (b, lab):
        active = lab / 'jepa/active.bin'
        require(digest(lab / 'mods/nano.jar') == meta['sha256']['jar'] and
                digest(active) == meta['sha256']['original'], 'changed runtime input')
        bench.warmup(b)
        b.expected.update(EXPECTED)
        bench.query(b, 'jepa mode', '[JEPA] mode=FULL chance=0% pending=0')
        bench.query(b, 'jepa memory', '[JEPA] memory_mode=off')
        for suite in suites(meta):
            challenge = suite == 'challenge'
            cases = bench.hunt_probes(seed) if suite=='probes' else bench.matrix(seed,challenge)
            if suite != 'baseline':
                # Rebuild the reused lanes including the floor under the old food.
                bench.reset(b)
                bench.checked(b, [f'fill {c["x"]-6} 189 {c["z"]-9} {c["x"]+6} 199 {c["z"]+9} air'
                                  for c in cases])
            bench.checked(b,[cmd for c in cases for cmd in bench.blocks(c)])
            b.sprint(20)
            controls[suite] = {}
            for arm in order(index, suite):
                bench.reset(b)
                model = 'candidate' if arm == 'candidate' else 'original'
                if digest(active) != meta['sha256'][model]:
                    shutil.copyfile(root / f'{model}.bin', lab / 'jepa/approved.bin')
                    bench.query(b, 'jepa reload', '[JEPA] reload actors=0 ')
                path = lab / f'{suite}-{arm}.json'
                mode = 'rules' if arm == 'rules' else 'model'
                count, before, after = bench.trial(b, lab, cases, mode, path)
                keys = (*EXPECTED, 'model', 'floor', 'predictions')
                if 'food_search' in meta:
                    keys += ('food_search','wolf_skills')
                if 'hunt_search' in meta:
                    keys += ('hunt_search',)
                control = dict(weights=digest(active), observations=digest(path),
                               before={k: before[k] for k in keys}, after={k: after[k] for k in keys})
                check_control(control, arm, meta)
                controls[suite][arm] = control
                print(seed, suite, arm, 'predictions', count, flush=True)
    (lab / 'run.json').write_text(json.dumps(dict(seed=seed, **meta, controls=controls)))


def summarize(rows):
    result = dict(count=len(rows))
    for arm in ARMS:
        outcomes = [r[arm] for r in rows]
        ticks = [o['end_tick'] for o in outcomes if o['success']]
        result[arm] = dict(success=len(ticks), median_tick=median(ticks) if ticks else None,
                           failures=dict(Counter(o['outcome'] for o in outcomes if not o['success'])),
                           changes=sum(o['changes'] for o in outcomes))
    matched = [(r['original'], r['candidate']) for r in rows]
    result['candidate_vs_original'] = dict(
        gains=sum(not old['success'] and new['success'] for old, new in matched),
        losses=sum(old['success'] and not new['success'] for old, new in matched),
        slower=sum(new['end_tick'] > old['end_tick'] for old, new in matched
                   if old['success'] and new['success']))
    return result


def food_work(outcome, samples):
    # "scans" is the cumulative Brain.decisions counter. Include the first
    # sighting in discovery. Until the deadline, a miss stays in discovery.
    end = outcome['end_tick']
    split = outcome['seen_tick'] if outcome['seen_tick'] is not None else end
    require(0 <= split <= end < len(samples), 'invalid food phase boundary')
    start, found, final = (samples[t]['scans'] for t in (0, split, end))
    require(0 <= start <= found <= final, 'decision counter decreased')
    return dict(discovery_ticks=split, discovery_decisions=found-start,
                after_sighting_ticks=end-split, after_sighting_decisions=final-found)


def report(root, seeds, meta):
    validate_seeds(seeds)
    result = dict(seeds=seeds, **meta, ticks=bench.TICKS, deadlines=bench.LIMIT, settings=EXPECTED,
                  mode='FULL', memory='off', rebirth=0, runs=[], pairs=[])
    if 'food_search' in meta:
        result['food_search_mode']=result.pop('food_search')
    if 'hunt_search' in meta:
        result['hunt_search_mode']=result.pop('hunt_search')
        result['probes']=[]
    for index, seed in enumerate(seeds):
        lab = root / str(seed)
        run = json.loads((lab / 'run.json').read_text())
        require(run['seed'] == seed and f'level-seed={seed}' in (lab / 'server.properties').read_text().splitlines(),
                'wrong world seed')
        require(inputs(lab / 'mods/nano.jar', root / 'original.bin', root / 'candidate.bin') ==
                {k: v for k, v in meta.items() if k not in ('food_search','hunt_search')}
                and all(run[k] == v for k, v in meta.items()), 'changed model or build')
        require(list(run['controls']) == list(suites(meta)), 'wrong suites')
        for suite, controls in run['controls'].items():
            require(tuple(controls) == order(index, suite), 'unexpected arm order')
            data, predictions = {}, {}
            for arm, control in controls.items():
                predictions[arm] = check_control(control, arm, meta)
                floor = control['before']['floor']
                require(result.setdefault('floor', floor) == floor, 'different floor modes')
                path = lab / f'{suite}-{arm}.json'
                require(digest(path) == control['observations'], 'changed raw observations')
                data[arm] = json.loads(path.read_text())
            result['runs'].append(dict(seed=seed, suite=suite, order=list(controls), predictions=predictions))
            cases=bench.hunt_probes(seed) if suite=='probes' else bench.matrix(seed,suite=='challenge')
            for row in bench.scored_pairs(data, seed, suite == 'challenge', ARMS, cases):
                if 'food_search' in meta:
                    first=data['original'][str(row['lane'])]['samples'][0]
                    row['start_sha256']=sha256(json.dumps(first,sort_keys=True,allow_nan=False).encode()).hexdigest()
                    if 'hunt_search' in meta:
                        bench.check_rotation(row,first)
                        row['observed_rotation']=first['rotation']
                if row['task']=='occluded' and 'hunt_search' in meta:
                    row['suite']=suite
                    for arm in ARMS:
                        samples=data[arm][str(row['lane'])]['samples']
                        outcome=row[arm]
                        outcome['work']=food_work(outcome,samples)
                        outcome['hit_tick']=next((s['tick'] for s in samples[:outcome['end_tick']+1]
                                                  if s['hits']),None)
                        if row.get('layout')=='sealed':
                            require(all(s['seen']=='none' and s['goal']!='PURSUE' and not s['hits']
                                        and not s['bites'] for s in samples), 'sealed wall false alarm')
                            require(outcome['outcome']=='timeout','invalid sealed control')
                if row['task'] == 'search':
                    for arm in ARMS:
                        samples = data[arm][str(row['lane'])]['samples']
                        row[arm]['work'] = food_work(row[arm], samples)
                result['probes' if suite=='probes' else 'pairs'].append(row)
    pairs = result['pairs']
    search = [p for p in pairs if p['task'] == 'search']
    result['food_search'] = {}
    for arm in ARMS:
        outcomes = [p[arm] for p in search]
        totals = Counter()
        for outcome in outcomes:
            totals.update(outcome['work'])
        result['food_search'][arm] = dict(attempts=len(outcomes),
            seen=sum(o['seen_tick'] is not None for o in outcomes),
            completed=sum(o['success'] for o in outcomes), **totals)
    result['species'] = {kind: summarize([p for p in pairs if p['species'] == kind]) for kind in bench.SPECIES}
    result['cases'] = {task: {kind: summarize([p for p in pairs if p['task'] == task and p['species'] == kind])
                              for kind in bench.SPECIES if any(p['task'] == task and p['species'] == kind for p in pairs)}
                       for task in bench.LIMIT}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=ROOT / 'build/nano.jar')
    parser.add_argument('--seeds', type=int, nargs='+', default=[28101, 28102, 28103])
    parser.add_argument('--port', type=int, default=25584)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--food-search',choices=('on','off'),help='require the v0.8.1 food search setting')
    parser.add_argument('--hunt-search',choices=('on','off'),help='include viewpoint and sealed wall probes')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--candidate', type=Path)
    source.add_argument('--report', type=Path, help='replay a raw comparison directory')
    args = parser.parse_args()
    validate_seeds(args.seeds)
    if args.report:
        root = args.report.resolve()
        meta = inputs(root / str(args.seeds[0]) / 'mods/nano.jar', root / 'original.bin', root / 'candidate.bin')
        run=json.loads((root/str(args.seeds[0])/'run.json').read_text())
        for key in ('food_search','hunt_search'):
            require(getattr(args,key) is None or getattr(args,key)==run.get(key), 'wrong replay mode')
            if key in run:
                meta[key]=run[key]
    else:
        meta = inputs(args.jar, ACTIVE, args.candidate)
        if args.food_search:
            meta['food_search']=args.food_search
        if args.hunt_search:
            require(args.food_search!='on','isolate the hunt trials')
            meta.update(hunt_search=args.hunt_search,food_search='off')
        root = Path(tempfile.mkdtemp(prefix='comparison-', dir=ROOT / 'build'))
        print(root, flush=True)
        shutil.copyfile(ACTIVE, root / 'original.bin')
        shutil.copyfile(args.candidate, root / 'candidate.bin')
        for index, seed in enumerate(args.seeds):
            collect(root, args.jar, seed, args.port, index, meta)
    evidence = report(root, args.seeds, meta)
    output = args.output or root / 'summary.json'
    require(output.suffix == '.json' and ROOT / 'server' not in output.resolve().parents,
            'choose a JSON path outside the server')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=output.parent, delete=False) as tmp:
        json.dump(evidence, tmp, indent=2, allow_nan=False)
        tmp.write('\n')
    Path(tmp.name).replace(output)
    print(output, flush=True)


if __name__ == '__main__':
    main()
