"""Repeatable local Minecraft tick sprint test. Requires a configured server and accepted EULA.

python3 tools/scale_test.py --jar build/v061/v060.jar --label v060 --profile auto --large
python3 tools/scale_test.py --label sync --profile auto --large --workers 0
python3 tools/scale_test.py --label async --profile auto --large --workers 1
Compare runs sequentially, on an otherwise idle machine. No joins, no player data.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import statistics
import struct
import subprocess
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT/'server'
OUTPUT = ROOT/'build/v061'
SEED = 6301
SOCIAL_SCENE = '100% cow, cumulative populations, ordinary summon, glass walls'
COUNTS = (100, 300, 600)
WARMUP = 200
BLOCK = 160
REPEATS = 3
PORT = 25569
COUNTERS = ('submitted','completed','applied','stale','rejected','batches')


def worker_delta(first,last):
    # Exclude prior populations and the current population's warmup.
    delta = {k: int(last[k])-int(first[k]) for k in COUNTERS}
    cpu_start, cpu_end = float(first['worker_cpu_ms']), float(last['worker_cpu_ms'])
    delta['worker_cpu_ms'] = (round(cpu_end-cpu_start, 6)
                              if min(cpu_start,cpu_end)>=0 else None)
    if any(value is not None and value<0 for value in delta.values()):
        raise RuntimeError(f'Inference counters decreased: {delta}')
    asynchronous = int(last['workers'])>0 and last['profile']!='FULL'
    if asynchronous and (not delta['submitted'] or not delta['applied']):
        raise RuntimeError(f'No async work submitted or applied during measurement: {delta}')
    if not asynchronous and delta['submitted']:
        raise RuntimeError(f'Unexpected async submissions in sync mode: {delta}')
    return delta


def check_spatial(stats, mode):
    if stats.get('spatial') != mode:
        raise RuntimeError(f"Expected spatial mode {mode}, got {stats.get('spatial')}")
    if mode == 'off':
        return
    if int(stats['spatial_mismatch']) or int(stats['spatial_fallback']):
        raise RuntimeError('Spatial candidate mismatch or fallback')
    if int(stats['spatial_queries']) <= 0 or int(stats['section_hits']) <= 0:
        raise RuntimeError('No shared section hits')
    expected = int(stats['spatial_queries']) if mode == 'verify' else 0
    if int(stats['spatial_checked']) != expected:
        raise RuntimeError('Incomplete spatial verification')


def check_floor(before, after):
    mode = before['floor']
    if after['floor'] != mode or int(after['floor_mismatch']):
        raise RuntimeError('flat movement mismatch or mode changed')
    hits = int(after['floor_hits']) - int(before['floor_hits'])
    checked = int(after['floor_checked']) - int(before['floor_checked'])
    if mode == 'sample':
        # All steps up to 1000, then one random position per window of 1000.
        def bounds(data):
            n = int(data['floor_sample_hits'])
            return min(n, 1000) + max(n-1000, 0)//1000, int(n > 1000 and n % 1000 != 0)
        low0, partial0 = bounds(before)
        low1, partial1 = bounds(after)
        valid = (int(after['floor_sample_hits']) - int(before['floor_sample_hits']) == hits
                 and low1-low0-partial0 <= checked <= low1-low0+partial1)
    else:
        valid = mode in ('verify', 'on', 'off') and checked == (hits if mode == 'verify' else 0)
    if hits < 0 or checked < 0 or checked > hits or (hits > 0) != (mode != 'off') or not valid:
        raise RuntimeError(f'unexpected flat movement counters mode={mode} hits={hits} checked={checked}')


def prepare(lab, jar):
    # Use private copies, including Fabric dependencies and settings. The world
    # above the spawn is disposable and is never linked to server/world.
    for name in ('fabric-server-launch.jar', 'server.jar', 'eula.txt'):
        shutil.copyfile(SERVER/name, lab/name)
    shutil.copytree(SERVER/'libraries', lab/'libraries')
    (lab/'mods').mkdir()
    for name in ('fabric-api.jar', 'workspace_proxy.jar'):
        if (SERVER/'mods'/name).is_file():
            shutil.copyfile(SERVER/'mods'/name, lab/'mods'/name)
    shutil.copyfile(jar, lab/'mods/nano.jar')
    (lab/'jepa').mkdir()
    shutil.copyfile(SERVER/'jepa/active.bin', lab/'jepa/active.bin')
    config = json.loads((SERVER/'jepa/settings.json').read_text())
    config.update(mode='FULL', chance=30)
    (lab/'jepa/settings.json').write_text(json.dumps(config))
    flat = dict(biome='minecraft:plains', structure_overrides=[],
                layers=[dict(block='minecraft:'+block, height=height)
                        for block,height in [('bedrock',1),('dirt',2),('grass_block',1)]])
    (lab/'server.properties').write_text(f'''server-ip=127.0.0.1
server-port={PORT}
online-mode=true
sync-chunk-writes=false
pause-when-empty-seconds=-1
level-name=bench
level-seed={SEED}
level-type=minecraft:flat
generator-settings={json.dumps(flat)}
generate-structures=false
view-distance=4
simulation-distance=3
difficulty=peaceful
''')


def summons(cows_only=False):
    layout = [(x, z) for z in range(-46, 47, 4) for x in range(-48, 49, 4)]
    random.Random(SEED).shuffle(layout)
    # Interleave up to 600 additional positions without disturbing the first 600.
    layout += [(x+2,z+2) for x,z in layout]
    for i, (x,z) in enumerate(layout, start=1):
        species = 'villager' if i%2 and not cows_only else 'cow'
        yield (f'summon {species} {x+.5} 190 {z+.5} '
               f'{{UUID:[I;{SEED},{i},0,{i*611957}],PersistenceRequired:1b,'
               f'Rotation:[{i*67%360}f,0f],Tags:["bench"]}}')


def scheduler_sample(pid):
    """Optional Linux CPU and runnable-queue time for this JVM's main game thread."""
    for task in (Path('/proc')/str(pid)/'task').glob('*'):
        try:
            if (task/'comm').read_text().strip() == 'Server thread':
                cpu, wait, _ = map(int, (task/'schedstat').read_text().split())
                return task.name, cpu, wait
        except (OSError, ValueError):
            continue
    return None


def scheduler_cost(before, after, ticks):
    if before is None or after is None or before[0] != after[0] or ticks <= 0:
        return None
    cpu, wait = after[1]-before[1], after[2]-before[2]
    if cpu <= 0 or wait < 0:
        return None
    return dict(cpu_ms_per_tick=cpu/ticks/1e6, runnable_wait_ms_per_tick=wait/ticks/1e6)


class Bench:
    def __init__(self, proc, logfile):
        self.proc = proc
        self.log = logfile
        self.expected = {}

    def send(self, *lines):
        self.proc.stdin.write('\n'.join(lines)+'\n')
        self.proc.stdin.flush()

    def wait(self, token):
        for line in self.proc.stdout:
            self.log.write(line)
            if token in line:
                return line.rstrip()
        raise RuntimeError('Server exited before '+token)

    def batch(self,*cmds):
        self.send(*cmds, 'say bench_stage')
        self.wait('bench_stage')

    def sprint(self, ticks):
        self.send(f'tick sprint {ticks}')
        summary = self.wait('Sprint completed')
        return float(re.search(r'or ([0-9.]+) ms per tick',summary).group(1))

    def game_time(self):
        self.send('time query gametime')
        return int(re.search(r'The game time is (\d+)', self.wait('The game time is ')).group(1))

    def stats(self, count):
        self.send('jepa stats')
        raw = self.wait('[JEPA] stats ')
        fields = dict(re.findall(r'(\w+)=(\S+)',raw))
        if int(fields['actors'])!=count or '/planner' not in fields['model']:
            raise RuntimeError(f'Expected {count} managed animals and active planner. {raw}')
        for key,value in self.expected.items():
            if fields.get(key)!=value:
                raise RuntimeError(f'Expected {key}={value}. {raw}')
        if 'workers' in fields and fields.get('failures')!='0':
            raise RuntimeError(f'Missing or non-zero inference failure count. {raw}')
        return fields

    def realtime(self, count, seconds):
        # A sprint bypasses vanilla pacing. Measure actual world ticks against
        # monotonic wall time in a separate, normally paced window instead.
        self.batch('tick rate 20','tick unfreeze')
        time.sleep(2)
        before=self.stats(count)
        sched_before=scheduler_sample(self.proc.pid)
        t0=self.game_time()
        start=time.monotonic()
        time.sleep(seconds)
        t1=self.game_time()
        duration=time.monotonic()-start
        sched_after=scheduler_sample(self.proc.pid)
        after=self.stats(count)
        self.send('tick query','say realtime_done')
        query=[]
        for line in self.proc.stdout:
            self.log.write(line)
            if 'realtime_done' in line: break
            if 'System chat: ' in line:query.append(line.split('System chat: ',1)[1].strip())
        if t1<=t0 or int(after['predictions'])<=int(before['predictions']):
            raise RuntimeError('No live game or inference updates')
        live=dict(actors=count,elapsed_ticks=t1-t0,wall_seconds=duration,
                  observed_tps=(t1-t0)/duration,initial_stats=before,final_stats=after,query=query)
        live['server_thread_scheduler']=scheduler_cost(sched_before,sched_after,t1-t0)
        if 'workers' in before:live['worker_delta']=worker_delta(before,after)
        print('Live',t1-t0,'ticks',round(duration,3),'seconds',round(live['observed_tps'],3),'TPS',query)
        return live

    def run(self, report, output):
        self.wait('Done (')
        self.batch('gamerule minecraft:spawn_mobs false','forceload add -80 -80 79 79')
        # Don't assume a particular number of startup ticks is sufficient.
        for _ in range(50):
            self.sprint(200)
            self.send('execute if loaded -70 190 -70 if loaded 70 190 70 '
                      'if loaded -70 190 70 if loaded 70 190 -70 run say loaded_ok',
                      'say check_load')
            ready=False
            for line in self.proc.stdout:
                self.log.write(line)
                if 'loaded_ok' in line: ready=True
                if 'check_load' in line: break
            if ready:break
        else: raise RuntimeError('Arena chunks never loaded')
        self.sprint(500)
        self.batch('tick freeze','time set noon','kill @e[type=!player]',
                   'fill -51 189 -51 51 189 51 stone',
                   'fill -51 190 -51 51 193 -51 glass','fill -51 190 51 51 193 51 glass',
                   'fill -51 190 -50 -51 193 50 glass','fill 51 190 -50 51 193 50 glass')
        if report.get('memory'):
            self.send('jepa memory '+report['memory'], 'say memory_set')
            matched = False
            for line in self.proc.stdout:
                self.log.write(line)
                if 'memory_set' in line: break
                if '[JEPA] memory_mode='+report['memory']+' species=cow' in line:
                    matched = True
            if not matched: raise RuntimeError('Could not enable requested memory mode')
        if report['profile']:
            self.batch('jepa performance '+report['profile'])
            self.expected['profile'] = report['profile'].upper()
        if report['workers'] is not None:
            self.batch(f"jepa performance workers {report['workers']}")
            self.expected['workers'] = str(report['workers'])
        if report.get('spatial'):
            self.expected['spatial'] = report['spatial']
        # Reload after arena cleanup so incidental spawn mobs cannot skew the zero-actor check.
        if 'reload_trial' in report:
            trial = report['reload_trial']
            self.batch('jepa reload')
            if self.stats(0)['model'] != trial['candidate']:
                raise RuntimeError('candidate did not load')
        if 'social' in report:
            self.expected['social'] = report['social']
        initial = self.stats(0)
        if 'floor' in initial:
            report['floor'] = initial['floor']
        # Legacy releases have no worker fields. Verify all available settings
        # stay fixed throughout the run, even when the CLI uses server defaults.
        self.expected = {k: initial[k] for k in ('profile','budget','workers','limit') if k in initial}
        if 'reload_trial' in report:
            self.expected['model'] = report['reload_trial']['candidate']
        report['effective'] = {k: v if k=='profile' else int(v) for k,v in self.expected.items() if k!='model'}
        if 'social' in report:
            self.expected['social'] = report['social']
            self.expected['model'] = initial['model']
        print('Settings', report['effective'],flush=True)
        commands = iter(summons(cows_only='social' in report))
        previous = 0
        for count in report['counts']:
            for _ in range((count-previous)//20):
                self.batch(*(next(commands) for _ in range(20)))
            previous = count
            self.stats(count)
            self.sprint(WARMUP)
            initial_stats = before = self.stats(count)
            samples = []
            start = self.game_time()
            for _ in range(REPEATS):
                ms = self.sprint(BLOCK)
                after = self.stats(count)
                # predictions counts inference completions across both paths.
                predictions = int(after['predictions']) - int(before['predictions'])
                if predictions<=0: raise RuntimeError('Arena is not ticking managed entities')
                # The frozen server can also advance ticks around the sprint.
                # Use the exact game clock for rates; MSPT is the sprint's value.
                end = self.game_time()
                if end<=start: raise RuntimeError('Game time did not advance')
                samples.append(dict(mspt=ms,elapsed_ticks=end-start,
                                    predictions_per_tick=predictions/(end-start),stats=after))
                start = end
                before = after
            # Inspect outside sprint windows to ensure every NPC actually moved
            # through its AI loop and the full scene remained in ticking chunks.
            self.send('jepa inspect')
            decisions=[]
            for line in self.proc.stdout:
                self.log.write(line)
                if '[JEPA] inspect ' in line:break
                if '[JEPA] id=' in line:
                    decisions.append(int(re.search(r' decisions=(\d+)',line).group(1)))
            if len(decisions)!=count or min(decisions)<1:
                raise RuntimeError(f'Inactive actors, only {sum(d>0 for d in decisions)} of {count} decided')
            item = dict(actors=count, minimum_decisions=min(decisions),
                        median_mspt=statistics.median(s['mspt'] for s in samples),
                        mean_predictions_per_tick=statistics.mean(s['predictions_per_tick'] for s in samples),
                        initial_stats=initial_stats,samples=samples)
            if 'floor' in report:
                for sample in samples:
                    stats = sample['stats']
                    if stats['floor'] != report['floor'] or int(stats['floor_mismatch']):
                        raise RuntimeError('flat movement mismatch or mode changed')
                check_floor(initial_stats, after)
            if 'workers' in initial_stats:
                item['worker_delta'] = worker_delta(initial_stats,after)
            report['runs'].append(item)
            if report.get('spatial'):
                check_spatial(after, report['spatial'])
            output.write_text(json.dumps(report,indent=2)+'\n')
            print(count, 'actors', [s['mspt'] for s in samples],
                  'median',item['median_mspt'],'mspt',round(item['mean_predictions_per_tick'],2),
                  'predictions/tick', 'min decisions', min(decisions),flush=True)
            if 'worker_delta' in item:
                print('  ', ' '.join(f'{k}={v}' for k,v in item['worker_delta'].items()),flush=True)
        if report.get('realtime_seconds'):
            report['realtime']=self.realtime(count,report['realtime_seconds'])
            if 'floor' in report:
                final = report['realtime']['final_stats']
                if final['floor'] != report['floor'] or int(final['floor_mismatch']):
                    raise RuntimeError('flat movement mismatch during real time measurement')
            if report.get('spatial'):
                check_spatial(report['realtime']['final_stats'], report['spatial'])
            output.write_text(json.dumps(report,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--jar',type=Path,default=ROOT/'build/nano.jar')
    parser.add_argument('--offline-candidate',type=Path,
                        help='reload a NAN2 candidate only inside this disposable world, then verify rollback')
    parser.add_argument('--spatial',choices=('off','verify','on'))
    parser.add_argument('--memory',choices=('off','places','adaptive'))
    parser.add_argument('--social',choices=('off','familiar','alarm'),
                        help='Use the v0.9 all-cow scene, including for the off control')
    parser.add_argument('--label',default='current')
    parser.add_argument('--profile', choices=('full','auto','eco'),
                        help='Optional performance setting for v0.6 and newer')
    parser.add_argument('--workers',type=int,choices=range(9),
                        help='v0.6.1+ inference workers (0 for sync). Omit for earlier versions.')
    parser.add_argument('--large',action='store_true',help='Append a 1,000 actor stage')
    parser.add_argument('--realtime',type=int,metavar='SECONDS',
                        help='Also measure normally paced TPS for the final population (5..300 seconds)')
    args=parser.parse_args()
    if args.social and args.offline_candidate:
        parser.error('Run social comparisons on the active model')
    if args.realtime is not None and not 5<=args.realtime<=300:
        parser.error('Use 5..300 seconds for the real-time check')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',args.label):
        parser.error('Use a simple alphanumeric run label')
    OUTPUT.mkdir(parents=True,exist_ok=True)
    output=OUTPUT/f'benchmark-{args.label}.json'
    with tempfile.TemporaryDirectory(prefix='benchmark-',dir=OUTPUT) as local:
        lab=Path(local)
        prepare(lab,args.jar)
        with zipfile.ZipFile(lab/'mods/nano.jar') as archive:
            version=json.loads(archive.read('fabric.mod.json'))['version']
        report=dict(label=args.label,memory=args.memory,version=version,counts=COUNTS+((1000,) if args.large else ()),
                    jar_sha256=hashlib.sha256((lab/'mods/nano.jar').read_bytes()).hexdigest(),
                    model_sha256=hashlib.sha256((lab/'jepa/active.bin').read_bytes()).hexdigest(),
                    mode='FULL',profile=args.profile,workers=args.workers,players=0,seed=SEED,
                    warmup=WARMUP,ticks_per_sample=BLOCK,
                    scene='50% cow, 50% villager, cumulative populations, ordinary summon, glass walls',runs=[])
        if args.social:
            report.update(social=args.social, scene=SOCIAL_SCENE)
        if args.offline_candidate:
            original = lab/'jepa/active.bin'
            candidate = lab/'jepa/approved.bin'
            shutil.copyfile(args.offline_candidate, candidate)
            def planner(path):
                magic, version = struct.unpack('>4sq', path.read_bytes()[:12])
                if magic != b'NAN2':
                    raise ValueError('expected a NAN2 model')
                return f'{version}/planner'
            trial = dict(original=planner(original), candidate=planner(candidate),
                         original_sha256=report['model_sha256'], rolled_back=False)
            if trial['original'] == trial['candidate']:
                raise ValueError('candidate version must be distinct')
            report.update(reload_trial=trial, model_sha256=hashlib.sha256(candidate.read_bytes()).hexdigest())
        if args.spatial:report['spatial']=args.spatial
        if args.realtime:report['realtime_seconds']=args.realtime
        print('Starting',version,output,flush=True)
        args=[str(ROOT/'tools/jdk/bin/java'),'-Xms1G','-Xmx3G','-XX:ActiveProcessorCount=2']
        if report.get('social'):
            args.extend(['-Djepa.social='+report['social'], '-Djava.io.tmpdir='+str(lab)])
        if report.get('spatial'):args.append('-Djepa.spatialCache='+report['spatial'])
        if (lab/'mods/workspace_proxy.jar').is_file():args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
        args.extend(['-jar','fabric-server-launch.jar','nogui'])
        with output.with_suffix('.log').open('w',buffering=1) as log:
            proc=subprocess.Popen(args,cwd=lab,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,text=True)
            bench=Bench(proc,log)
            try:
                bench.run(report,output)
                if 'reload_trial' in report:
                    if hashlib.sha256(original.read_bytes()).hexdigest() != report['model_sha256']:
                        raise RuntimeError('candidate file mismatch')
                    bench.batch('tick freeze', 'jepa rollback')
                    bench.expected['model'] = trial['original']
                    before = bench.stats(report['counts'][-1])
                    bench.sprint(40)
                    after = bench.stats(report['counts'][-1])
                    trial['restored_sha256'] = hashlib.sha256(original.read_bytes()).hexdigest()
                    trial['post_rollback_predictions'] = int(after['predictions'])-int(before['predictions'])
                    if (trial['restored_sha256'] != trial['original_sha256']
                            or trial['post_rollback_predictions'] <= 0):
                        raise RuntimeError('rollback or resumed inference failed')
                    trial['rolled_back'] = True
                    output.write_text(json.dumps(report,indent=2)+'\n')
            finally:
                if proc.poll() is None:
                    bench.send('stop')
                    for line in proc.stdout: log.write(line)
                if proc.wait()!=0: raise RuntimeError('Unexpected server exit, see '+str(log.name))
        print('PASS',output,flush=True)


if __name__=='__main__':
    main()
