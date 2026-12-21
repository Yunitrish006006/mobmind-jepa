"""Short AUTO load probes with an isolated GameTest player. Run after build.sh."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from scale_test import Bench, ROOT, SEED, prepare

BUILD = ROOT / 'build'
JDK = ROOT / 'tools/jdk/bin'
PORT = 25573


def player_mod(lab):
    classes = lab / 'player-classes'
    cp = f'{BUILD}/cp/*:{ROOT}/server/libraries/net/fabricmc/fabric-loader/0.20.1/*'
    subprocess.run([JDK / 'javac', '--release', '25', '-proc:none', '-cp', cp,
                    '-d', classes, ROOT / 'tests/MemoryPlayer.java'], check=True)
    with zipfile.ZipFile(lab / 'mods/memory-player.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(
            schemaVersion=1, id='memory_player', version='1.0.0', environment='server',
            entrypoints={'server': ['bench.MemoryPlayer']})))
        for file in classes.rglob('*.class'):
            jar.write(file, file.relative_to(classes))


def spawn(kind, x, z, index):
    return (f'summon {kind} {x+.5} 190 {z+.5} '
            f'{{UUID:[I;{SEED},7,{index},{index*611957}],PersistenceRequired:1b,'
            f'OnGround:1b,Rotation:[0f,0f],Tags:["load","mob{index}"]}}')


class Load(Bench):
    def lines(self, *commands):
        self.send(*commands, 'say load_end')
        for line in self.proc.stdout:
            self.log.write(line)
            if 'load_end' in line:
                return
            yield line
        raise RuntimeError('Server exited during load test')

    def inspect(self):
        return [dict(re.findall(r'(\w+)=(\S+)', line)) for line in self.lines('jepa inspect')
                if '[JEPA] id=' in line]

    def read_stats(self):
        self.send('jepa stats')
        row = dict(re.findall(r'(\w+)=(\S+)', self.wait('[JEPA] stats ')))
        if (row['profile'] != 'AUTO' or row['workers'] != '1' or row['failures'] != '0'
                or row['rows'] != '0' or '/planner' not in row['model']):
            raise RuntimeError(f'unexpected settings or errors {row}')
        return row

    def window(self, scene, count, memory):
        before = self.read_stats()
        if int(before['actors']) != count:
            raise RuntimeError(f'{scene} wrong population {before}')
        self.sprint(10)
        early = self.inspect()  # catch transient bites and recall before arrival
        self.sprint(110)  # replace the entire vanilla tick query history after inspection
        query = ''.join(self.lines('tick query'))
        match = re.search(r'P95: ([\d.]+)ms P99: ([\d.]+)ms\. Sample: (\d+)', query)
        if not match or int(match[3]) > 110:
            raise RuntimeError(f'Unexpected tick sample {query}')
        after = self.read_stats()
        end = self.inspect()
        if not early or not end or int(after['predictions']) <= int(before['predictions']):
            raise RuntimeError(f'{scene} inactive')
        result = dict(scene=scene, actors=count, survivors=len(end), ticks=120,
                      p95_ms=float(match[1]), p99_ms=float(match[2]), sample=int(match[3]))
        for key in ('submitted', 'stale', 'rejected', 'applied', 'predictions'):
            result[key] = int(after[key]) - int(before[key])
        result['stale_per_submitted'] = (result['stale'] / result['submitted']
                                         if result['submitted'] else None)
        if scene == 'nearby':
            player = ''.join(self.lines('execute positioned 0 190 0 if entity '
                                        '@a[name=test-mock-player,distance=..5] run say nearby_ok'))
            result['near'] = sum(a['tier'] == 'near' for a in end)
            valid = 'nearby_ok' in player and result['near'] > 0
        elif scene == 'combat':
            result['bites'] = sum(int(a['bites']) for a in end if a['species'] == 'wolf')
            result['hurt_at_10'] = sum(int(a['damage']) > 0 for a in early if a['species'] == 'cow')
            valid = result['bites'] > 0 and result['hurt_at_10'] > 0
        else:
            result['recalling_at_10'] = sum(a['recall'] == 'food' for a in early)
            def fed(group):
                return sum(int(a['eat_ticks']) > self.meals[a['lineage']]
                           and float(a['hunger']) < 100 for a in group)
            result['second_meals'] = fed(end)
            result['eating_at_120'] = sum(a['goal'] == 'eat' for a in end)
            # Keep the timing window above unchanged. Goal selection and the
            # first actual decrease in hunger can be a decision interval apart.
            self.sprint(180)
            followup = self.inspect()
            result['second_meals_at_300'] = fed(followup)
            valid = (len(end) == len(followup) == count and all(a['memory_mode'] == memory for a in end)
                     and (result['recalling_at_10'] > 0) == (memory == 'adaptive'))
        if not valid:
            raise RuntimeError(f'Unverified scenario {result}')
        print(result, flush=True)
        return result

    def reset(self):
        self.batch('kill @e[tag=load]')
        self.sprint(25)
        self.batch('kill @e[type=item]', 'kill @e[type=experience_orb]')

    def measure(self, memory):
        self.wait('Done (')
        self.batch('gamerule minecraft:spawn_mobs false', 'forceload add -48 -48 47 47',
                   'jepa rebirth chance 0', 'jepa performance auto', 'jepa performance workers 1',
                   'jepa performance budget 48', 'jepa memory ' + memory)
        for _ in range(40):
            self.sprint(200)
            if 'arena_ready' in ''.join(self.lines(
                    'execute if loaded -40 190 -40 if loaded 40 190 40 run say arena_ready')):
                break
        else:
            raise RuntimeError('arena not loaded')
        self.batch('tick freeze', 'time set noon', 'kill @e[type=!player]',
                   'fill -32 189 -32 32 189 45 stone', 'gamemode survival @a',
                   'tp @a 0.5 190 0.5', *(spawn('cow', i%8*3-11, i//8*3-11, i) for i in range(64)))
        self.sprint(200)
        yield self.window('nearby', 64, memory)
        self.reset()

        self.batch('tp @a 0.5 190 42.5')
        for i in range(12):
            x, z = i%4*8-12, i//4*8-8
            self.batch(spawn('wolf', x, z, i), spawn('cow', x, z+1, i+12))
        self.batch('execute as @e[type=wolf,tag=load] run jepa needs 100 0')
        yield self.window('combat', 24, memory)
        self.reset()

        self.batch('fill -17 189 -3 17 189 -1 grass_block',
                   'fill -17 189 9 17 189 11 grass_block',
                   *(spawn('cow', i%16*2-15, i//16*12-2, i) for i in range(32)),
                   'execute as @e[tag=load] run jepa needs 100 0')
        self.sprint(45)
        self.meals = {a['lineage']: int(a['eat_ticks']) for a in self.inspect()
                      if int(a['eat_ticks']) > 0 and float(a['hunger']) < 100}
        if len(self.meals) != 32:
            raise RuntimeError(f'only {len(self.meals)} fed')
        self.batch('execute as @e[tag=load] run jepa needs 0 100')
        self.sprint(50)
        self.batch(*(f'tp @e[tag=mob{i}] {i%16*2-14.5} 190 {i//16*12-9.5} 180 0'
                     for i in range(32)),
                   'execute as @e[tag=load] run jepa needs 100 0')
        yield self.window('recall', 32, memory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--memory', choices=('off', 'adaptive'), required=True)
    mode = parser.parse_args().memory
    output = BUILD / f'memory-load-{mode}.json'
    with tempfile.TemporaryDirectory(prefix='memory-load-', dir=BUILD) as folder:
        lab = Path(folder)
        prepare(lab, BUILD / 'nano.jar')
        player_mod(lab)
        props = lab / 'server.properties'
        props.write_text(re.sub(r'server-port=\d+', f'server-port={PORT}', props.read_text()))
        args = [JDK / 'java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
        if (lab / 'mods/workspace_proxy.jar').exists():
            args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
        with output.with_suffix('.log').open('w', buffering=1) as log:
            proc = subprocess.Popen([*args, '-jar', 'fabric-server-launch.jar', 'nogui'], cwd=lab,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            bench = Load(proc, log)
            try:
                windows = list(bench.measure(mode))
            finally:
                if proc.poll() is None:
                    bench.send('stop')
                    for line in proc.stdout:
                        log.write(line)
                if proc.wait():
                    raise RuntimeError(f'Server failed, see {log.name}')
    output.write_text(json.dumps(dict(memory=mode, seed=SEED, windows=windows,
        jar_sha256=hashlib.sha256((BUILD/'nano.jar').read_bytes()).hexdigest(),
        model_sha256=hashlib.sha256((ROOT/'server/jepa/active.bin').read_bytes()).hexdigest()), indent=2)+'\n')
    print(output)


if __name__ == '__main__':
    main()
