"""Observe autonomous cow populations on three isolated loopback servers, in sequence.

Requires the configured local server and accepted EULA used by scale_test.py.
python3 -B tools/ecology_population.py --jar build/nano.jar --output build/v1/matrix/population.json
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Timer
import zipfile

if __package__:
    from . import scale_test as scale
else:
    import scale_test as scale


LAB = scale.ROOT/'build/v1/matrix'
SEEDS = (10101, 10102, 10103)
# Name -> (center X, grass blocks). All interiors are 3x3 with the same stone walls.
PENS = {'abundant': (-32, 9), 'shared': (0, 1), 'bare': (32, 0)}
STARTS = ((0, 0, 0), (-1, 0, -90), (1, 0, 90), (0, 1, 180))
TICKS = (0, 100, 200, 600, 1200, 1800, 2400, 3000, 3600, 4200, 4800, 5400, 6000, 6600, 7200, *range(8400, 36001, 1200))
CAPACITY = 12000
RATE = 5
COOLDOWN = 6000
LIMIT = 12
MATURITY = 24000


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def setup(seed):
    index = 0
    for x, patches in PENS.values():
        yield f'fill {x-2} 189 -2 {x+2} 194 2 stone hollow'
        if patches == 9:
            yield f'fill {x-1} 189 -1 {x+1} 189 1 grass_block'
        elif patches == 1:
            yield f'setblock {x} 189 0 grass_block'
        for dx, dz, yaw in STARTS:
            index += 1
            yield (f'summon cow {x+dx+.5} 190 {dz+.5} '
                   f'{{UUID:[I;{seed},{index},0,{index*611957}],Age:0,OnGround:1b,'
                   f'PersistenceRequired:1b,Rotation:[{yaw}f,0f],Tags:["founder"]}}')
    yield 'execute as @e[type=cow,tag=founder] run jepa needs 90 0'


def fields(line):
    return dict(re.findall(r'(\w+)=(\S+)', line))


class Matrix(scale.Bench):
    def query(self, *commands):
        self.send(*commands, 'say matrix_done')
        rows = []
        for line in self.proc.stdout:
            self.log.write(line)
            if 'matrix_done' in line:
                return rows
            if re.search(r'ERROR|Unknown or incomplete command|Incorrect argument|not loaded|joined the game', line):
                raise RuntimeError(line)
            if '[JEPA] ' in line:
                rows.append(line.split('[JEPA] ', 1)[1].strip())
        raise RuntimeError('Server stopped during query')

    def census(self):
        pens = {}
        for name, (x, _) in PENS.items():
            rows = self.query(f'execute positioned {x} 189 0 run jepa ecology stock cow 1',
                              f'execute as @e[type=cow,x={x-1},y=190,z=-1,dx=2,dy=3,dz=2] run jepa inspect')
            stock, = [fields(r) for r in rows if r.startswith('stock=cow ')]
            cows = [fields(r) for r in rows if r.startswith('id=')]
            pens[name] = stock, cows
        totals, = [fields(r) for r in self.query('jepa ecology') if r.startswith('ecology=on ')]
        return totals, pens

    def observe(self, seed, samples):
        self.wait('Done (')
        self.query('tick freeze', 'gamerule minecraft:spawn_mobs false',
                   'gamerule minecraft:random_tick_speed 0', 'gamerule minecraft:mob_griefing false', 'forceload add -48 -16 47 15')
        self.sprint(850)
        self.batch('kill @e[type=!player]')
        self.sprint(25)
        # Start in TEST so any naturally generated mobs killed above never
        # contribute to the ecology counters. Only the founders run in FULL.
        self.query('jepa mode full')
        self.expected.update(profile='FULL', workers='0', social='off')
        self.stats(0)
        status, = [fields(r) for r in self.query('jepa rebirth') if r.startswith('mode=FULL ')]
        require(status['chance'] == '0%' and status['pending'] == '0', status)
        self.query(*setup(seed))
        start = self.game_time()
        history = {name: {} for name in PENS}
        for target in TICKS:
            if target:
                # Account for any extra game ticks at the boundary of a frozen sprint.
                self.sprint(target - samples[-1]['tick'])
            elapsed = self.game_time() - start
            require(target <= elapsed <= target+2, (target, elapsed))
            totals, pens = self.census()
            require(self.game_time() == start+elapsed, 'Unfrozen census')
            self.stats(int(totals['living']))
            samples.append(measure(elapsed, totals, pens, history, samples[-1] if samples else None))


def measure(tick, totals, pens, history, previous, *, layout=PENS, species=None):
    """Join lineages across frozen snapshots. A missed meal or newborn fails reconciliation."""
    before = previous['pens'] if previous else {}
    elapsed = tick - previous['tick'] if previous else 0
    result = {}
    seen = set()
    for name, (_, patches) in layout.items():
        stock, cows = pens[name]
        capacity = patches*CAPACITY
        remaining = int(stock['remaining'])
        require(int(stock['patches']) == patches and int(stock['capacity']) == capacity
                and 0 <= remaining <= capacity, (name, stock))
        prior = history[name]
        founders = {key for key, value in prior.items() if value['parent_a'] == 'none'}
        current = {}
        for cow in cows:
            key = cow['lineage']
            require(key not in seen and cow['species'] in (species[name] if species else ('cow',)) and cow['life'] == '1', cow)
            seen.add(key)
            parents = cow['parent_a'], cow['parent_b']
            if not previous:
                require(int(cow['age_ticks']) == 0 and parents == ('none', 'none')
                        and float(cow['hunger']) == 90 and float(cow['fatigue']) == 0
                        and int(cow['nutrition']) == int(cow['consumed']) == 0, cow)
            elif key not in prior:
                require(set(parents) <= (founders if tick < MATURITY else prior.keys())
                        and len(set(parents)) == 2 and int(cow['age_ticks']) < 0, ('unexpected newcomer', cow))
                a, b = (prior[k] for k in parents)
                require(a['species'] == b['species'] == cow['species'], ('cross-species birth', cow))
                family_a = {a['lineage'], a['parent_a'], a['parent_b']} - {'none'}
                family_b = {b['lineage'], b['parent_a'], b['parent_b']} - {'none'}
                require(not family_a & family_b, ('related parents', cow))
            else:
                old = prior[key]
                require(cow['species'] == old['species'] and parents == (old['parent_a'], old['parent_b'])
                        and int(cow['consumed']) >= int(old['consumed'])
                        and int(cow['decisions']) > int(old['decisions']), ('inactive or reset', cow))
            current[key] = cow
        require(previous or (len(current) == len(STARTS) and remaining == capacity), name)
        # Retain a departed cow's last known consumption. The world counter below
        # prevents treating unobserved consumption between census and death as zero.
        prior.update(current)
        births = len(prior) - len(STARTS)
        deaths = len(prior) - len(current)
        consumed = sum(int(c['consumed']) for c in prior.values())
        restored = consumed + remaining - capacity
        last = before.get(name, {})
        require(0 <= restored-last.get('restored', 0) <= patches*RATE*elapsed,
                ('impossible regrowth', name, tick, restored, last))
        require(deaths >= last.get('deaths', 0), ('reappearing cow', name))
        result[name] = dict(living=len(cows), births=births, deaths=deaths, remaining=remaining,
                            consumed=consumed, restored=restored,
                            mature_offspring=sum(c['parent_a'] != 'none' and int(c['age_ticks']) >= 0 for c in cows),
                            hungry=sum(float(c['hunger']) >= 45 for c in cows))
    counts = {field: int(totals[field]) for field in ('living', 'births', 'deaths', 'food_used', 'reborn')}
    require(counts['reborn'] == 0 and int(totals.get('native_births', 0)) == 0, counts)
    for field in ('living', 'births', 'deaths', 'consumed'):
        expected = counts['food_used' if field == 'consumed' else field]
        require(sum(row[field] for row in result.values()) == expected,
                ('unreconciled census', tick, field, counts, result))
    return dict(tick=tick, **counts, pens=result)


def summarize(samples, layout=PENS):
    require(len(samples) == len(TICKS) and samples[-1]['tick'] >= TICKS[-1], 'Incomplete observation')
    summary = {}
    for name, (_, patches) in layout.items():
        rows = [s['pens'][name] for s in samples]
        peak = max(r['living'] for r in rows)
        # Check cooldowns before calves mature and the local population
        # limit throughout, including the next generation.
        extinct = any(r['living'] == 0 for r in rows)
        # One enclosure may have several species. Apply the population cap
        # separately, while the maximum number of founder pairs stays fixed.
        peak_per_species = max((kind['living'] for r in rows for kind in r.get('species', {}).values()), default=peak)
        boom = peak_per_species > LIMIT or any(s['tick'] < MATURITY and
                    r['births'] > len(STARTS)//2 * (1+s['tick']//COOLDOWN) for s, r in zip(samples, rows))
        summary[name] = dict(peak=peak, extinct=extinct, boom=boom,
                             stable=all(r['living'] == len(STARTS) for r in rows),
                             minimum_stock=min(r['remaining'] for r in rows),
                             below_quarter=bool(patches and any(r['remaining'] < patches*CAPACITY//4 for r in rows)),
                             recovered=any(b['remaining'] > a['remaining'] for a, b in zip(rows, rows[1:])),
                             **rows[-1])
    return summary


def verify(summary):
    for name, row in summary.items():
        require(not row['extinct'] and not row['boom'], (name, row))
    rich, shared, bare = (summary[name] for name in PENS)
    require(rich['births'] > 0 and rich['mature_offspring'] > 0 and rich['restored'] > 0, rich)
    require(shared['below_quarter'] and shared['recovered'] and shared['consumed'] > CAPACITY,
            shared)
    require(rich['consumed'] > shared['consumed'], summary)
    require(bare['stable'] and not bare['births'] and bare['consumed'] == 0, bare)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def launch(lab, jar, run, metadata):
    scale.prepare(lab, jar)
    seed = run['seed']
    for key, path in [('jar', 'mods/nano.jar'), ('model', 'jepa/active.bin'), ('server', 'server.jar')]:
        require(digest(lab/path) == metadata[key+'_sha256'], f'{key} changed between trials')
    settings = lab/'jepa/settings.json'
    config = json.loads(settings.read_text())
    config.update(mode='TEST', chance=0, profile='FULL', workers=0, memory='OFF')
    settings.write_text(json.dumps(config))
    props = lab/'server.properties'
    values = dict(line.split('=', 1) for line in props.read_text().splitlines())
    values.update({'level-seed': seed, 'server-ip': '127.0.0.1', 'server-port': 25596, 'white-list': 'true'})
    props.write_text(''.join(f'{k}={v}\n' for k, v in values.items()))
    args = [scale.ROOT/'tools/jdk/bin/java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2',
            '-XX:TieredStopAtLevel=1', '-Djava.io.tmpdir='+str(lab), '-Djepa.ecology=on', '-Djepa.social=off']
    if (lab/'mods/workspace_proxy.jar').is_file():
        args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    args.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (LAB/f'{seed}.log').open('w', buffering=1) as log, subprocess.Popen(
            args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=dict(os.environ, TMPDIR=str(lab))) as proc:
        timer = Timer(480, proc.kill)
        timer.start()
        try:
            Matrix(proc, log).observe(seed, run['samples'])
        finally:
            try:
                out, _ = proc.communicate('stop\n', timeout=40)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
            finally:
                timer.cancel()
            log.write(out)
        require(proc.returncode == 0, log.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=LAB/'population.json')
    args = parser.parse_args()
    LAB.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.jar) as archive:
        version = json.loads(archive.read('fabric.mod.json'))['version']
    report = dict(version=version, jar_sha256=digest(args.jar), model_sha256=digest(scale.SERVER/'jepa/active.bin'),
                  server_sha256=digest(scale.SERVER/'server.jar'), driver_sha256=digest(Path(__file__)),
                  ecology='on', social='off', profile='FULL', workers=0, chance=0, initial_needs=[90, 0],
                  founders_per_pen=len(STARTS), patches={k: v[1] for k, v in PENS.items()},
                  capacity_per_patch=CAPACITY, max_regrowth_per_tick_per_patch=RATE,
                  restored_formula='consumed + remaining - initial_stock', cooldown_ticks=COOLDOWN,
                  local_limit=LIMIT, maturity_ticks=MATURITY,
                  target_ticks=TICKS, worlds=[], passed=False)
    for seed in SEEDS:
        run = dict(seed=seed, samples=[])
        report['worlds'].append(run)
        try:
            with tempfile.TemporaryDirectory(dir=LAB, prefix=f'{seed}-') as local:
                launch(Path(local), args.jar, run, report)
            run['summary'] = summarize(run['samples'])
            print(seed, run['summary'], flush=True)
        finally:
            args.output.write_text(json.dumps(report, indent=2)+'\n')
    for run in report['worlds']:
        verify(run['summary'])
    report['passed'] = True
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    print('PASS', args.output)


if __name__ == '__main__':
    main()
