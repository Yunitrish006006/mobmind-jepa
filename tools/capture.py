"""Offline integration harness. Only creates/modifies disposable worlds in build/lab."""
import os, sys, subprocess, pathlib, time
from pathlib import Path

root=Path(__file__).resolve().parents[1]
isolated=__name__!='__main__' and os.environ.get('NANO_SPECIES_TEST')=='1'
lab=root/('build/species' if isolated else 'build/lab')
if isolated and os.environ.get('NANO_LIFE_TEST')=='1':
    import tempfile
    lab=Path(tempfile.mkdtemp(dir=root/'build',prefix='rebirth-'))
lab.mkdir(parents=True,exist_ok=True)
for name in ('libraries','mods','fabric-server-launch.jar','server.jar','eula.txt'):
    if not (lab/name).exists(): (lab/name).symlink_to(root/'server'/name)
(lab/'jepa').mkdir(exist_ok=True)
(root/'server/jepa/data').mkdir(exist_ok=True,parents=True)
if not isolated and not (lab/'jepa/data').exists(): (lab/'jepa/data').symlink_to(root/'server/jepa/data')

def send(*commands):
    for c in commands:
        print(c,file=proc.stdin,flush=True)
def wait_for(token):
    for line in proc.stdout:
        log.write(line)
        if any(s in line for s in ('ERROR','Done (','[JEPA]','sprint','Incorrect','Unknown','Failed','Exception','expected','Expected','Invalid','loaded chunks')):
            print(line.rstrip(),flush=True)
        if token in line: return line
    raise RuntimeError('server exited before '+token)
def barrier():
    send('say next_stage')
    wait_for('next_stage')
def arena(seed):
    send('forceload add -32 -32 31 31','tick sprint 150')
    wait_for('Sprint completed')

    send('fill -21 189 -21 21 189 21 stone','fill -21 190 -21 21 194 21 glass hollow','fill -20 190 -20 20 194 20 air')
    for x in (-15,-5,5,15):
        for z in (-15,-5,5,15):
            h=(seed+x*7+z*13+seed*(x//10)*(z//10))%4
            block=['oak_planks','cobblestone','oak_leaves','stone'][h]
            send(f'fill {x} 190 {z} {x+3} {190+h} {z+1} {block}',
                 f'setblock {x-2} 190 {z+1} crafting_table',
                 f'setblock {x-2} 190 {z} oak_door[half=lower]',
                 f'setblock {x-2} 191 {z} oak_door[half=upper]')
    send('fill -4 189 -4 4 189 4 water','fill 7 189 -3 9 189 2 lava',
         'fill -19 194 -19 -7 194 18 stone','fill -20 190 -20 -20 193 20 stone',
         'fill -19 190 -20 -7 193 -20 stone','fill -19 190 20 -7 193 20 stone',
         'summon cow 2 190 2','summon sheep -8 190 8','summon item 0 190 6 {Item:{id:"minecraft:apple",count:1}}')
    barrier()
def spawn(n):
    for i in range(n):
        x,z=-16+(i%6)*6,-16+(i//6)*6
        while any(a<=x<=a+3 for a in (-15,-5,5,15)) and any(a<=z+3<=a+1 for a in (-15,-5,5,15)): z+=1
        send(f'execute positioned {x+.5} 191 {z+3.5} rotated {(i*67)%360} 0 run jepa spawn')
    barrier()
def launch(seed,port=25566):
    global proc,log
    log=open(lab/f'{seed}.log','w',buffering=1)
    (lab/'server.properties').write_text(f'''server-ip=127.0.0.1
server-port={port}
online-mode=true
sync-chunk-writes=false
pause-when-empty-seconds=-1
level-seed={seed}
level-name=lab{seed}
view-distance=4
simulation-distance=3
difficulty={'normal' if isolated else 'peaceful'}
''')
    proc=subprocess.Popen([str(root/'tools/jdk/bin/java'),'-Xms1G','-Xmx3G','-XX:ActiveProcessorCount=2',
        *(['-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts'] if (lab/'mods/workspace_proxy.jar').exists() else []),
        '-jar','fabric-server-launch.jar','nogui'],cwd=lab,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,text=True)
    wait_for('Done (')
def stop():
    send('jepa clear','forceload remove all','stop')
    for line in proc.stdout:log.write(line)
    log.close()
    assert proc.wait()==0
if __name__=='__main__':
    for spec in sys.argv[1:]:
        seed,ticks=map(int,spec.split(':'))
        launch(seed)
        try:
            arena(seed)
            spawn(36)
            send('jepa collect start',f'tick sprint {ticks}')
            wait_for('Sprint completed')
            send('jepa collect stop','jepa stats')
            status=wait_for('[JEPA] stats')
            assert ' rows=0 ' not in status and ' dropped=0 ' in status, status
        finally: stop()
