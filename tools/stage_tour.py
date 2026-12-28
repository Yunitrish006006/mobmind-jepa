"""Exercise the installed guide via a non-operator Fabric visitor on a disposable server."""
import json
from pathlib import Path
import subprocess
import zipfile
import tour
from ecology_population import digest, fields, require, scale

PROBE=scale.ROOT/'tests/TourProbe.java'


def prepare(lab):
    folder=lab/'bench/datapacks'
    folder.mkdir(parents=True)
    tour.write_pack(folder/'mobmind.zip')
    subprocess.run([scale.ROOT/'tools/jdk/bin/javac','-proc:none','-cp',
                    'build/cp/*:server/libraries/net/fabricmc/fabric-loader/0.20.1/*',
                    '-d',lab,PROBE],check=True,cwd=scale.ROOT)
    with zipfile.ZipFile(lab/'mods/probe.jar','w') as jar:
        jar.writestr('fabric.mod.json',json.dumps(dict(schemaVersion=1,id='tour_probe',version='1.0.0',
                     environment='server',entrypoints=dict(server=['probe.TourProbe']))))
        jar.write(lab/'probe/TourProbe.class','probe/TourProbe.class')


def state(bench,*actions):
    rows=bench.query(*(f'tourprobe {i}' for i in (*actions,0)))
    record,=[fields(r) for r in rows if r.startswith('trigger=')]
    return record


def check_pools(bench):
    # Force a vanilla precipitation tick on a dark edge of the open frog
    # pond. A cold control must freeze before the legacy upgrade is applied.
    edge='50 302 38'
    tick=f'execute positioned {edge} run tourprobe 6'
    def check(condition):
        require(bench.query(f'execute {condition} run jepa ecology'),condition)
    check('if data storage safari:state pools_v1')
    check('if biome 50 303 38 minecraft:plains')
    bench.query('fillbiome 48 300 32 63 307 47 minecraft:snowy_plains',tick)
    check(f'if block {edge} ice')
    bench.query('setblock 51 302 38 packed_ice','forceload remove 64 32',
                'data remove storage safari:state pools_v1','function safari:load')
    for _ in range(10):
        bench.sprint(40)
        if bench.query('execute if data storage safari:state pools_v1 run jepa ecology'):
            break
    else:
        raise RuntimeError('Pool upgrade did not finish')
    check('unless data storage safari:state tickets')
    for x,expected in [(48,1),(64,0)]:
        bench.query(f'execute store success storage safari:test forced byte 1 run forceload query {x} 32')
        check(f'if data storage safari:test {{forced:{expected}b}}')
    bench.query('forceload add 64 32',tick)
    check(f'if block {edge} water')
    check('if block 51 302 38 packed_ice')
    check('if biome 50 303 38 minecraft:plains')
    check('if biome 50 301 38 minecraft:snowy_plains')
    check('if biome 50 303 39 minecraft:snowy_plains')
    bench.query('setblock 51 302 38 water')
    return dict(control='ice',after_upgrade='water',forced_chunks_preserved=True)


def run(bench):
    bench.query('forceload add 0 0 127 95')
    for _ in range(30):
        bench.sprint(40)
        if bench.query('execute if data storage safari:state ready if loaded 127 302 95 run jepa ecology'):
            break
    else:
        raise RuntimeError('Tour not built')
    pools=check_pools(bench)
    labels=bench.query('execute as @e[tag=mm_label] run jepa ecology')
    require(len(labels)==48,len(labels))
    entry=state(bench,5,3,4)
    require(entry['x']=='8' and entry['y']=='306' and entry['z']=='14' and entry['creative']=='true',entry)
    opened=state(bench,2,1)
    require(opened['trigger']=='1',opened)
    state(bench,3)
    require(entry['hud']=='true' and state(bench,2,63,3)['hud']=='false',entry)
    require(state(bench,2,63,3)==entry,'HUD toggle')
    selected={}
    for i,k in enumerate(tour.KINDS):
        x,z=tour.spot(i)
        position=state(bench,2,10+i,3)
        require(position['waiting']=='true' and int(position['x'])==x+8 and int(position['z'])==z+14
                and position['y']=='306' and position['trigger']=='0', (k,position))
        require(state(bench,4)['waiting']=='false',k)
        animals=[fields(r) for r in bench.query(f'execute as {tour.selector(i,k)} run jepa inspect')
                 if r.startswith('id=')]
        require(animals and all(a['species']==k for a in animals),(k,animals))
        selected[k]=len(animals)
    wrap=state(bench,2,61,3,4)
    require(wrap==entry,wrap)
    bench.sprint(8)
    herd=[fields(r) for r in bench.query('execute as @e[tag=mm_guest] run jepa inspect') if r.startswith('id=')]
    require(len(herd)==sum(selected.values()),len(herd))
    require(not bench.query('execute as @e[tag=mm_meal] run jepa ecology'),'meal request not processed')
    for a in herd:
        require(float(a['hunger'])>0 or a['species']=='magma_cube',a)
    wild=state(bench,2,64,3)
    require(wild['creative']=='false' and all(560<=int(wild[key])<=720 for key in ('x','z')),wild)
    require(state(bench,2,62,3,4)==entry,'return from survival')
    return dict(pools=pools,wild=wild,selected=selected,entry=entry,menu=opened,wrap=wrap,labels=len(labels),managed=len(herd),
                tour_sha256=digest(Path(tour.__file__)),probe_sha256=digest(PROBE))
