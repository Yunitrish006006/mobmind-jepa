"""Paired 26.4 herd trials. Requires the configured server and accepted EULA."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from threading import Timer
from concurrent.futures import ThreadPoolExecutor
import zipfile

from behavior_benchmark import checked
from scale_test import Bench, ROOT, prepare

BASE = ROOT/'build/herd09'
PROBE = ROOT/'tests/herd/HerdProbe.java'
MODES = ('off', 'familiar', 'alarm')
SEEDS = (90241, 90242, 90243, 90244)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compile_probe(root, jar):
    classes = root/'probe'
    cp = f"{jar}:{ROOT}/build/cp/*:{ROOT}/server/libraries/net/fabricmc/fabric-loader/0.20.1/*"
    subprocess.run([ROOT/'tools/jdk/bin/javac', '-J-Djava.io.tmpdir='+str(root), '--release','25',
                    '-proc:none','-cp',cp,'-d',classes,PROBE], check=True)
    with zipfile.ZipFile(root/'herd.jar','w') as mod:
        mod.writestr('fabric.mod.json',json.dumps(dict(schemaVersion=1, id='herd_probe',
            version='1.0.0', environment='server', depends={'mc_jepa_nano':'*'},
            entrypoints={'server':['nano.HerdProbe']})))
        for path in classes.rglob('*.class'):
            mod.write(path, str(path.relative_to(classes)))


def trial(b):
    b.wait('Done (')
    checked(b, ['tick freeze','gamerule minecraft:spawn_mobs false','gamerule minecraft:random_tick_speed 0',
                'forceload add -80 -80 79 79','time set midnight','jepa mode full','jepa rebirth chance 0',
                'jepa memory off','jepa performance full','jepa performance workers 0',
                'jepa performance navigation off','jepa performance spatial off'])
    b.expected.update(profile='FULL',workers='0',navigation='off',spatial='off')
    b.sprint(850)
    b.batch('kill @e[type=!player]')
    b.sprint(25)
    checked(b,[f'fill {x-20} 189 {z-20} {x+19} 189 {z+19} stone'
               for z in range(-60,61,40) for x in range(-60,61,40)])
    checked(b,[f"fill {x-20} 229 -80 {x+19} 229 -41 stone" for x in range(-60,61,40)])
    checked(b,[f"fill {x-20} 229 -40 {x+19} 229 -1 stone" for x in (-60,-20)])
    b.sprint(20)
    b.stats(0)
    checked(b,['herdprobe'])
    b.sprint(1480)
    checked(b,["jepa stats"])


def launch(root, seed, mode, port):
    lab=root/f'{seed}-{mode}'
    lab.mkdir()
    prepare(lab,root/'nano.jar')
    shutil.copyfile(root/'herd.jar',lab/'mods/herd.jar')
    props=lab/'server.properties'
    settings=dict(line.split('=',1) for line in props.read_text().splitlines())
    settings.update({'level-seed':seed,'server-ip':'127.0.0.1','server-port':port,
                     'white-list':'true','difficulty':'normal'})
    props.write_text(''.join(f'{k}={v}\n' for k,v in settings.items()))
    command=[ROOT/'tools/jdk/bin/java','-Xms1G','-Xmx3G','-XX:ActiveProcessorCount=2','-XX:TieredStopAtLevel=1',
             '-Djava.io.tmpdir='+str(lab), '-Djepa.social='+mode]
    if (lab/'mods/workspace_proxy.jar').is_file():
        command.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    command.extend(['-jar','fabric-server-launch.jar','nogui'])
    with (lab/'server.log').open('w',buffering=1) as log, subprocess.Popen(
            command,cwd=lab,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,text=True) as proc:
        timer=Timer(480,proc.kill)
        timer.start()
        try:
            trial(Bench(proc,log))
        finally:
            try:
                if proc.poll() is None:
                    proc.stdin.write('stop\n')
                    proc.stdin.flush()
                out,_=proc.communicate(timeout=40)
            except (BrokenPipeError,subprocess.TimeoutExpired):
                proc.kill()
                out,_=proc.communicate()
            finally:
                timer.cancel()
            log.write(out)
    if proc.returncode or not (lab/'herd.json').exists():
        raise RuntimeError(f'Check {lab}/server.log')
    print(seed,mode,'done',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jar',type=Path,required=True)
    p.add_argument('--run',required=True)
    p.add_argument('--dev',action='store_true')
    p.add_argument('--port',type=int,choices=(25591,25592),default=25591)
    args=p.parse_args()
    if Path(args.run).name!=args.run or args.run in ('.','..',''):
        p.error('choose one new directory name')
    root=BASE/args.run
    root.mkdir(parents=True)
    shutil.copyfile(args.jar,root/'nano.jar')
    compile_probe(root,root/'nano.jar')
    seeds=[91001] if args.dev else SEEDS
    meta=dict(seeds=seeds,dev=args.dev,jar=digest(root/'nano.jar'),probe=digest(PROBE),
              driver=digest(Path(__file__)),model=digest(ROOT/'server/jepa/active.bin'),
              server=digest(ROOT/'server/server.jar'))
    (root/'run.json').write_text(json.dumps(meta,indent=2)+'\n')
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i,seed in enumerate(seeds):
            rotation=i%len(MODES)
            order=MODES[rotation:]+MODES[:rotation]
            runs=[pool.submit(launch,root,seed,mode,args.port+j) for j,mode in enumerate(order)]
            for run in runs:
                run.result()


if __name__=='__main__':
    main()
