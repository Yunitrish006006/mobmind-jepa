"""Run staged ecology checks against a private loopback copy of the configured server."""
import argparse
import importlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Timer

from ecology_population import Matrix, digest, fields, require, scale

LAB = scale.ROOT/'build/stages'
SUITES = ('grass','village','night','flight','transitions','nests','mixed','water','land','nether','tour','moss','strikes','loot','harvest','meals','meal_cost','generations','care','families','passage','company','experience','pack','flock_cost','migration','region','hud')


def prepare(lab, jar, seed, mode, port=25592):
    scale.prepare(lab, jar)
    settings = lab/'jepa/settings.json'
    config = json.loads(settings.read_text())
    config.update(mode='TEST', chance=0, profile='FULL', workers=0, memory='OFF')
    settings.write_text(json.dumps(config))
    props = lab/'server.properties'
    lines = dict(line.split('=', 1) for line in props.read_text().splitlines())
    lines.update({'level-seed':seed, 'server-ip':'127.0.0.1','server-port':port,
                  'white-list':'true','difficulty':'hard'})
    props.write_text(''.join(f'{k}={v}\n' for k, v in lines.items()))
    if mode == 'rules':
        (lab/'jepa/active.bin').unlink()


def launch(lab, log_file, restarting, action, mode, social="off"):
    args = [scale.ROOT/'tools/jdk/bin/java','-Xms1G','-Xmx3G','-XX:ActiveProcessorCount=2',
            '-XX:TieredStopAtLevel=1','-Djava.io.tmpdir='+str(lab),'-Djepa.ecology=on','-Djepa.social='+social]
    if (lab/'mods/workspace_proxy.jar').is_file():
        args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
    tour=(lab/'bench/datapacks/mobmind.zip').is_file()
    if tour:
        args.append('-Djepa.tour=true')
    args.extend(['-jar','fabric-server-launch.jar','nogui'])
    with log_file.open('w', buffering=1) as log, subprocess.Popen(
            args, cwd=lab, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=dict(os.environ,TMPDIR=str(lab))) as proc:
        timer = Timer(600,proc.kill)
        timer.start()
        try:
            bench=Matrix(proc,log)
            bench.wait('Done (')
            bench.query('tick freeze')
            if restarting:
                for _ in range(50):
                    bench.sprint(5)
                    if bench.query('execute if loaded -40 190 0 if loaded 40 190 0 run jepa ecology'):
                        break
                else:
                    raise RuntimeError('Saved chunks unavailable')
            else:
                bench.query('gamerule minecraft:spawn_mobs false', 'gamerule minecraft:random_tick_speed 0',
                            'time set midnight','forceload add -48 -16 47 15')
                bench.sprint(850)
                bench.batch('kill @e[type=!player,tag=!mm_label]' if tour else 'kill @e[type=!player]')
                bench.sprint(25)
                bench.query('jepa mode full')
                if mode=='model':
                    bench.expected.update(profile='FULL',workers='0',social=social)
                    bench.stats(0)
            status, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
            require(restarting or status['living']=='0',status)
            result=action(bench)
            if not restarting:
                bench.query('save-all flush')
        finally:
            try:
                out,_=proc.communicate('stop\n',timeout=45)
            except subprocess.TimeoutExpired:
                proc.kill()
                out,_=proc.communicate()
            finally:
                timer.cancel()
            log.write(out)
        require(proc.returncode==0,log_file)
        return result


def run(suite,jar,seed,output,mode,port=25592):
    module=importlib.import_module('stage_'+suite)
    report=dict(suite=suite,seed=seed,mode=mode,passed=False,jar_sha256=digest(jar),
                driver_sha256=digest(Path(__file__)),suite_sha256=digest(Path(module.__file__)),
                model_sha256=digest(scale.SERVER/'jepa/active.bin') if mode=='model' else None,
                server_sha256=digest(scale.SERVER/'server.jar'))
    name=f'{suite}-{seed}-{mode}'
    output.mkdir(parents=True,exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=LAB,prefix=name+'-') as temp:
            lab=Path(temp)
            prepare(lab,jar,seed,mode,port)
            if hasattr(module,"prepare"):
                module.prepare(lab)
            before=module.before if hasattr(module,'before') else module.run
            social=getattr(module,'SOCIAL','off')
            res=launch(lab,output/(name+'.log'),False,before,mode,social)
            report['result']=res
            after=getattr(module,'verify_restart',getattr(module,'after',None))
            if after:
                report['reloaded']=launch(lab,output/(name+'-restart.log'),True,
                                            lambda b: after(b,res),mode,social)
        report['passed']=True
    finally:
        (output/(name+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS',name,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suites',nargs='+',choices=SUITES)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=LAB/'reports')
    parser.add_argument('--seed',type=int,default=10201)
    parser.add_argument('--mode',choices=['rules','model'],default='model')
    parser.add_argument('--port',type=int,default=25592,help='isolated loopback port (0 for an ephemeral port)')
    args=parser.parse_args()
    LAB.mkdir(exist_ok=True,parents=True)
    for suite in args.suites:
        run(suite,args.jar,args.seed,args.output,args.mode,args.port)
