"""MerchantMenu and hive availability controls on a disposable loopback server."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from ecology_stages import LAB, digest, launch, prepare, require, scale
from stage_village import confirm, inspect, totals
from stage_flight import actors, spawn

PROBE=scale.ROOT/'tests/TradeProbe.java'


def install(lab):
    classes=lab/'probe'
    classes.mkdir()
    subprocess.run([scale.ROOT/'tools/jdk/bin/javac','--release','25','-proc:none','-cp',
                    'build/cp/*:server/libraries/net/fabricmc/fabric-loader/0.20.1/*',
                    '-d',classes,PROBE],cwd=scale.ROOT,check=True)
    with zipfile.ZipFile(lab/'mods/probe.jar','w') as jar:
        jar.writestr('fabric.mod.json',json.dumps(dict(schemaVersion=1,id='trade_probe',
                     version='1.0.0',environment='server',entrypoints=dict(server=['probe.TradeProbe']))))
        for f in classes.rglob('*.class'):
            jar.write(f,f.relative_to(classes))


def trade(bench):
    bench.query('time set noon','fill -2 244 -2 2 249 2 stone hollow','setblock 1 245 0 composter',
                'summon villager 0.5 245 0.5 {Tags:["seller"],Xp:1,'
                'VillagerData:{profession:"minecraft:farmer",type:"minecraft:plains",level:1},'
                'Offers:{Recipes:[{buy:{id:"minecraft:wheat",count:17},sell:{id:"minecraft:emerald",count:1},'
                'uses:0,maxUses:1}]}}')
    offer='entity @e[tag=seller,limit=1] Offers.Recipes[{uses:1}]'
    confirm(bench,'unless data '+offer)
    before,=inspect(bench,'tag=seller')
    receipt=bench.query('execute as @e[tag=seller] run probe_trade')
    require(receipt==['traded=17wheat output=1emerald'],receipt)
    confirm(bench,'if data '+offer)
    bench.sprint(1200)
    after,=inspect(bench,'tag=seller')
    require(after['job']=='true' and after['trading']=='false' and after['lineage']==before['lineage']
            and totals(bench)['food_used']==0,after)
    confirm(bench,'unless data '+offer)
    return dict(receipt=receipt[0],restocked=True,seller=after)


def hives(bench):
    for x in (-24,24):
        bench.query(f'fill {x-2} 189 -1 {x+5} 192 1 stone hollow',
                    f'fill {x+2} 190 0 {x+4} 191 0 stone')
        for px in (x-1,x+1):
            bench.query(f'setblock {px} 189 0 dirt', f'setblock {px} 190 0 dandelion',
                        spawn('bee',px,'founder'))
    bench.query('execute as @e[tag=founder] run jepa needs 90 0')
    bench.sprint(150)
    founders=actors(bench,'tag=founder')
    require(len(founders)==4 and all(int(a['nutrition'])>=6000 and a['nectar']=='true'
                                    and a['ready_at']=='0' for a in founders),founders)
    require(totals(bench)['births']==0,founders)
    for x in (-24,24):
        bench.query(f'fill {x-1} 190 0 {x+4} 191 0 air')
    bench.query('setblock 28 190 0 beehive[facing=west]')
    test='type=bee,x=22,y=189,z=-1,dx=7,dy=3,dz=2'
    parents=actors(bench,test)
    for _ in range(20):
        bench.sprint(10)
        if totals(bench)['births']:
            break
    children=actors(bench,test+',tag=!founder')
    control=actors(bench,'type=bee,x=-26,y=189,z=-1,dx=7,dy=3,dz=2')
    require(len(children)==1 and {children[0]['parent_a'],children[0]['parent_b']}
            =={a['lineage'] for a in parents} and int(children[0]['age_ticks'])<0, (children,actors(bench,test)))
    require(totals(bench)['births']==1 and len(control)==2 and all(a['ready_at']=='0' for a in control),control)
    return dict(founders=founders,child=children[0],without_hive=control)


def controls(bench):
    return dict(trade=trade(bench),hives=hives(bench))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=LAB/'reports')
    args=parser.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=LAB,prefix='controls-') as temp:
        lab=Path(temp)
        prepare(lab,args.jar,10201,'model')
        install(lab)
        result=launch(lab,args.output/'controls.log',False,controls,'model')
    report=dict(suite='controls',seed=10201,passed=True,result=result,jar_sha256=digest(args.jar),
                driver_sha256=digest(Path(__file__)),probe_sha256=digest(PROBE))
    (args.output/'controls.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS controls')
