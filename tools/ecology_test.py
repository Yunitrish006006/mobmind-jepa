"""Exercise autonomous courtship and rebirth on a disposable local world, then restart it.

Requires the configured server and accepted EULA used by scale_test.py.
python3 -B tools/ecology_test.py --jar build/nano.jar --output build/v1/ecology.json
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Timer
from uuid import UUID

if __package__:
    from .ecology_population import Matrix, digest, fields, require, scale
else:
    from ecology_population import Matrix, digest, fields, require, scale


LAB = scale.ROOT/'build/v1/ecology'
PARENTS = (0x00FE40, 0xFF0080)
IDS = {str(UUID(int=n)) for n in PARENTS}
DONOR = str(UUID(int=3))


def cow(tag, x, uid):
    return (f'summon cow {x+.5} 190 4.5 {{UUID:[I;0,0,0,{uid}],Age:0,OnGround:1b,'
            f'PersistenceRequired:1b,Tags:["{tag}"]}}')


def check_traits(child, parents):
    # Java UUID.hashCode folds the four 32-bit words. Check all three traits
    # using integer rounding, independent of the game's floating point code.
    uid = UUID(child['lineage']).int
    seed = uid ^ (uid >> 32) ^ (uid >> 64) ^ (uid >> 96)
    traits = int(child['traits'], 16)
    for shift in (0, 8, 16):
        low, high = sorted((int(p['traits'], 16) >> shift) & 255 for p in parents)
        weight = 255 + 2*((seed >> shift) & 255)
        expected = low + ((high-low)*weight+510)//1020
        require(((traits >> shift) & 255) == expected, ('inheritance', shift, child, parents))


class Trial(Matrix):
    def read(self):
        now = self.game_time()
        rows = self.query('jepa ecology', 'jepa rebirth', 'jepa inspect',
                          # Any nonzero vanilla love timer produces a duplicate status row.
                          'execute as @e[type=cow] if data entity @s InLove '
                          'unless data entity @s {InLove:0} run jepa rebirth',
                          *(f'execute positioned {x} 189 4 run jepa ecology stock cow 0' for x in (4, 5)))
        totals, = [fields(r) for r in rows if r.startswith('ecology=on ')]
        queue, = [fields(r) for r in rows if r.startswith('mode=FULL ')]
        require(queue['chance'] == '100%', queue)
        patches = [fields(r) for r in rows if r.startswith('stock=cow ')]
        require(len(patches) == 2 and all(p['capacity'] == '12000' for p in patches), patches)
        cows = [fields(r) for r in rows if r.startswith('id=')]
        require(all(c['species'] == 'cow' and c['manual'] == 'false' for c in cows), cows)
        animals = {c['lineage']: c for c in cows}
        require(len(animals) == len(cows) == int(totals['living']), totals)
        require(now == self.game_time(), 'World advanced during inspection')
        return dict(time=now, cows=animals, pending=int(queue['pending']),
                    stock=[int(p['remaining']) for p in patches],
                    **{k: int(totals[k]) for k in ('births', 'deaths', 'reborn', 'food_used')})

    def pair(self):
        state = self.read()
        require(state['cows'].keys() == IDS and state['births'] == state['reborn'] == 0
                and state['pending'] == state['deaths'] == 1, state)
        parents = state['cows'].values()
        require(all(int(c['nutrition']) == int(c['consumed']) and int(c['ready_at']) == 0
                    for c in parents), ('premature charge', state))
        require(state['food_used'] == sum(int(c['consumed']) for c in parents), state)
        progress, = {int(c['courting']) for c in parents}
        state['progress'] = progress
        return state

    def court(self):
        for _ in range(40):
            self.sprint(10)
            state = self.pair()
            if state['progress'] >= 12:
                require(state['progress'] < 40 and all(int(c['nutrition']) >= 6000 and
                        int(c['eat_ticks']) > 0 for c in state['cows'].values()), state)
                return state
        raise RuntimeError(('No autonomous courtship', state))

    def before(self, report):
        self.wait('Done (')
        self.query('tick freeze', 'gamerule minecraft:spawn_mobs false',
                   'gamerule minecraft:random_tick_speed 0', 'gamerule minecraft:mob_griefing false', 'forceload add 0 0 15 15')
        self.sprint(850)
        self.batch('kill @e[type=!player]')
        self.sprint(25)
        # Two adjacent grass blocks keep both adults within three blocks.
        # The donor is isolated on stone and dies only after both parents exist.
        self.query('jepa mode full', 'fill 3 189 3 6 194 5 stone hollow',
                   'fill 4 189 4 5 189 4 grass_block', 'fill 9 189 3 11 194 5 stone hollow',
                   cow('left', 4, PARENTS[0]), cow('right', 5, PARENTS[1]), cow('donor', 10, 3),
                   'execute as @e[type=cow,tag=!donor] run jepa needs 90 0')
        report['initial'] = initial = self.read()
        require(initial['cows'].keys() == IDS | {DONOR} and initial['stock'] == [12000, 12000]
                and all(float(initial['cows'][key]['hunger']) == 90 and
                        int(initial['cows'][key]['nutrition']) == 0 for key in IDS), initial)
        self.query('kill @e[tag=donor]')
        report['first'] = first = self.court()
        self.query('damage @e[tag=left,limit=1] 1 minecraft:generic')
        self.sprint(15)
        report['interrupted'] = interrupted = self.pair()
        hurt = interrupted['cows'][str(UUID(int=PARENTS[0]))]
        require(hurt['damage'] == '1' and hurt['goal'] == 'flee' and interrupted['progress'] == 0
                and all(first['cows'][key]['nutrition'] == interrupted['cows'][key]['nutrition']
                        for key in IDS), interrupted)
        # At contact 59, introduce a visible, stationary wild wolf without
        # damage. The final AI observation must catch it before either debit.
        approaching = self.court()
        self.sprint(58-approaching['progress'])
        report['last_tick'] = last = self.pair()
        require(last['progress'] == 59, last)
        self.query('rotate @e[tag=left,limit=1] facing entity @e[tag=right,limit=1] eyes',
                   'execute as @e[tag=left,limit=1] at @s anchored eyes positioned ^ ^ ^0.45 run '
                   'summon wolf ~ ~-0.45 ~ {NoAI:1b,NoGravity:1b,Tags:["threat"]}')
        self.sprint(2)
        report['threat'] = threat = self.pair()
        # The next priority scan may already be facing away. Check the
        # direct sighting counter across the interval, plus response and HP.
        require(threat['progress'] == 0 and any(
                c['goal'] == 'flee' and int(c['direct']) > int(last['cows'][key]['direct'])
                and c['hp'] == last['cows'][key]['hp']
                for key, c in threat['cows'].items()), threat)
        self.query('kill @e[tag=threat]')
        report['retry'] = retry = self.court()
        deadline = retry['time'] + 60 - retry['progress']
        require(deadline >= interrupted['time']+60 and retry['time'] > first['time'], retry)
        self.sprint(57-retry['progress'])
        report['near_birth'] = near = self.pair()
        require(near['progress'] == 60 + near['time'] - deadline and near['progress'] < 60, near)
        self.sprint(5)
        report['born'] = born = self.read()
        require(born['pending'] == born['births'] == born['deaths'] == 1 and born['reborn'] == 0
                and IDS < born['cows'].keys() and DONOR not in born['cows'], born)
        child_id, = born['cows'].keys() - IDS
        child = born['cows'][child_id]
        require(child['life'] == '1' and int(child['age_ticks']) < 0
                and {child['parent_a'], child['parent_b']} == IDS
                and all(int(child[k]) == 0 for k in ('injuries', 'nutrition', 'ready_at', 'consumed')), child)
        parents = [born['cows'][key] for key in IDS]
        check_traits(child, parents)
        for parent in parents:
            require(int(parent['nutrition']) == int(parent['consumed'])-6000
                    and int(parent['ready_at']) == deadline+6000 and int(parent['age_ticks']) > 0,
                    parent)
        self.query(cow('returning', 10, 4))
        report['saved'] = saved = self.read()
        reborn = saved['cows'][DONOR]
        require(saved['pending'] == 0 and saved['reborn'] == saved['births'] == 1
                and reborn['life'] == '2' and reborn['traits'] == initial['cows'][DONOR]['traits']
                and reborn['parent_a'] == reborn['parent_b'] == 'none'
                and int(reborn['nutrition']) == int(reborn['ready_at']) == 0, saved)
        require(all(0 < n < 12000 for n in saved['stock']), saved)
        self.query('save-all flush')

    def after(self, report):
        self.wait('Done (')
        self.query('tick freeze')
        saved = report['saved']
        for _ in range(40):
            self.sprint(10)
            status, = [fields(r) for r in self.query('jepa ecology') if r.startswith('ecology=on ')]
            if int(status['living']) == len(saved['cows']):
                break
        else:
            raise RuntimeError(('Saved animals unavailable', status))
        report['loaded'] = loaded = self.read()
        require(loaded['cows'].keys() == saved['cows'].keys(), loaded)
        elapsed = loaded['time'] - saved['time']
        require(0 < elapsed < 700 and loaded['pending'] == 0, loaded)
        # Both patches were last grazed before 60 uninterrupted courtship ticks,
        # beyond the 40-tick regrowth delay. A reset would report full capacity.
        require(loaded['stock'] == [n+5*elapsed for n in saved['stock']], (saved, loaded))
        for key, before in saved['cows'].items():
            after = loaded['cows'][key]
            for field in ('life', 'traits', 'nutrition', 'ready_at', 'parent_a', 'parent_b', 'injuries'):
                require(before[field] == after[field], (key, field, before, after))
        # A calf that is itself reborn must keep both parents and lose body state.
        child_id, = loaded['cows'].keys() - IDS - {DONOR}
        self.query('kill @e[type=cow,tag=!returning,tag=!left,tag=!right]', cow('next', 10, 5))
        report['child_reborn'] = after = self.read()
        child = after['cows'][child_id]
        require(after['pending'] == 0 and after['reborn'] == 1 and child['life'] == '2'
                and {child['parent_a'],child['parent_b']} == IDS and int(child['nutrition']) == 0, after)


def run(lab, stage, report):
    args = [scale.ROOT/'tools/jdk/bin/java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2',
            '-XX:TieredStopAtLevel=1', '-Djava.io.tmpdir='+str(lab), '-Djepa.ecology=on', '-Djepa.social=off']
    if (lab/'mods/workspace_proxy.jar').is_file():
        args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    args.extend(['-jar', 'fabric-server-launch.jar', 'nogui'])
    with (LAB/(stage.__name__+'.log')).open('w', buffering=1) as log, subprocess.Popen(
            args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=dict(os.environ, TMPDIR=str(lab))) as proc:
        timer = Timer(300, proc.kill)
        timer.start()
        try:
            stage(Trial(proc, log), report)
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
    parser.add_argument('--output', type=Path, default=LAB/'trial.json')
    args = parser.parse_args()
    LAB.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(passed=False, jar_sha256=digest(args.jar), driver_sha256=digest(Path(__file__)))
    try:
        with tempfile.TemporaryDirectory(dir=LAB, prefix='world-') as local:
            lab = Path(local)
            scale.prepare(lab, args.jar)
            settings = lab/'jepa/settings.json'
            config = json.loads(settings.read_text())
            config.update(mode='TEST', chance=100, profile='FULL', workers=0, memory='OFF')
            settings.write_text(json.dumps(config))
            props = lab/'server.properties'
            props.write_text(props.read_text().replace(f'server-port={scale.PORT}', 'server-port=25597')
                             + 'white-list=true\n')
            run(lab, Trial.before, report)
            run(lab, Trial.after, report)
        report['passed'] = True
    finally:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
    print('PASS', args.output)


if __name__ == '__main__':
    main()
