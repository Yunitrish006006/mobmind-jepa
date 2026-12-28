"""Stage 4. Submerged meals, competing vanilla tasks and live bucket transfer."""
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

if __package__:
    from .ecology_population import fields, require
    from .region_check import delta, regions
    from .stage_flight import condition, debit, spawn, totals
    from .stage_transitions import snapshot, check_prey, changed, one, spawn as seeded
else:
    from ecology_population import fields, require
    from region_check import delta, regions
    from stage_flight import condition, debit, spawn, totals
    from stage_transitions import snapshot, check_prey, changed, one, spawn as seeded

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT/'tests/WaterProbe.java'
FISH = ('cod','salmon','tropical_fish','pufferfish')
BUCKETS = dict(zip((*FISH,'axolotl','tadpole'),range(-36,25,12),strict=True))
VARIANT = 0x01020301


def prepare(lab):
    # The probe never ships with the mod or touches the configured server.
    cp = f'{ROOT}/build/cp/*:{ROOT}/server/libraries/net/fabricmc/fabric-loader/0.20.1/*'
    subprocess.run([ROOT/'tools/jdk/bin/javac','-proc:none','-cp',cp,'-d',lab,PROBE],check=True)
    with zipfile.ZipFile(lab/'mods/water_probe.jar','w') as jar:
        jar.writestr('fabric.mod.json',json.dumps(dict(schemaVersion=1,id='water_probe',version='1.0.0',
                     environment='server',entrypoints=dict(server=['probe.WaterProbe']))))
        jar.write(lab/'probe/WaterProbe.class','probe/WaterProbe.class')


def read(bench, tag):
    rows = bench.query(f'execute as @e[tag={tag}] run jepa inspect',f'execute as @e[tag={tag}] run waterprobe')
    probes = {fields(r)['water']:fields(r) for r in rows if r.startswith('water=')}
    keys = ('species','lineage','goal','controller','seen','hits','bites','consumed','last_meal','nutrition')
    values = []
    for r in rows:
        if r.startswith('id='):
            entity = fields(r)
            values.append({k:entity[k] for k in keys} | probes[entity['id']])
    return values


def single(bench, tag):
    mob, = read(bench,tag)
    return mob


def feed(bench):
    kinds = (*FISH,'squid','glow_squid','dolphin','nautilus')
    pens = dict(zip(kinds,range(-35,36,10),strict=True))
    for kind,x in pens.items():
        bench.query(f'fill {x-1} 189 -1 {x+1} 191 1 stone',f'setblock {x} 190 0 water')
    bench.query('setblock 15 191 0 sea_lantern')
    bench.sprint(10)
    for kind,x in pens.items():
        bench.query(spawn(kind,x,kind))
        if kind in ('dolphin','nautilus'):
            bench.query(f'summon item {x+.5} 190 0.5 {{Item:{{id:"minecraft:cod",count:1}},PickupDelay:0s}}')
    bench.query('execute as @e[type=!item,type=!player] run jepa needs 90 0')
    bench.sprint(20)
    bright = single(bench,'glow_squid')
    require(bright['consumed']=='0',bright)
    bench.query('setblock 15 191 0 stone')
    bench.sprint(45)
    meals = {kind:single(bench,kind) for kind in kinds}
    for kind,mob in meals.items():
        item = kind in ('dolphin','nautilus')
        require(mob['wet']=='true' and mob['last_meal']==('item' if item else 'block')
                and 0<int(mob['nutrition'])==int(mob['consumed'])==(3000 if item else debit(bench,pens[kind],kind)),mob)
    used = totals(bench)['food_used']
    require(used==sum(int(m['consumed']) for m in meals.values()) and condition(bench,'unless entity @e[type=item]'),meals)
    return dict(bright=bright,meals=meals,food_used=used)


def priorities(bench):
    # Each animal can eat at its initial position. The mount, defense and air
    # tasks must take priority even when food is visible and already in reach.
    for x in (-36,-24,-12,0,12,24,36):
        bench.query(f'fill {x-4} 209 -2 {x+4} 217 2 stone hollow',
                    f'fill {x-3} 210 -1 {x+3} 214 1 water')
    bench.query('fill -13 210 -1 -11 214 1 stone','fill -12 210 0 -12 211 0 water',
                spawn('dolphin',-36,'air','Air:100s,',210),
                spawn('nautilus',-24,'ride','Passengers:[{id:"minecraft:armor_stand",Marker:1b}],',210),
                *(f'summon item {x+.5} 210 0.5 {{Item:{{id:"minecraft:salmon",count:1}},PickupDelay:0s}}'
                  for x in (-36,-24)),
                spawn('pufferfish',-12,'puff',y=210), spawn('cow',-12,'intruder','NoAI:1b,',210),
                spawn('squid',0,'ink',y=210),spawn('guardian',-3,'guard','NoAI:1b,',210),
                spawn('glow_squid',12,'chase',y=210),spawn('axolotl',9,'hunter','NoAI:1b,',210),
                spawn('salmon',24,'bearfish',y=210),spawn('polar_bear',21,'bear','NoAI:1b,',210),
                'fill 36 210 -1 36 214 1 stone',spawn('drowned',35,'diver',y=210),
                spawn('villager',37,'victim','NoAI:1b,',210),
                'execute as @e[y=209,x=-40,z=-2,dx=80,dy=7,dz=4,type=!item,type=!armor_stand] run jepa needs 90 0',
                'damage @e[tag=ink,limit=1] 1 minecraft:mob_attack by @e[tag=guard,limit=1]',
                'summon arrow 36 216 0 {Tags:["projectile"],NoGravity:1b}',
                'damage @e[tag=victim,limit=1] 1 minecraft:trident by @e[tag=projectile,limit=1] from @e[tag=diver,limit=1]')
    bench.sprint(5)
    first = {tag:single(bench,tag) for tag in ('air','ride','puff','ink','chase','bearfish','diver')}
    require(all(m['consumed']=='0' for m in first.values()),first)
    require(all(first[t]['controller']=='vanilla' for t in ('air','ride','puff'))
            and int(first['air']['air'])<140 and first['ride']['mounted']=='true',first)
    for tag,enemy in [('ink','guardian'),('chase','axolotl'),('bearfish','polar_bear')]:
        require(first[tag]['goal']=='flee' and first[tag]['seen']==enemy and first[tag]['wet']=='true',first[tag])
    require(not read(bench,'guard') and condition(bench,'if entity @e[tag=guard]'),first)
    # Isolate direct-hit credit from swimming speed. Keep the same victim and
    # let the vanilla melee goal choose and perform the actual strike.
    bench.query('fill 36 210 -1 36 214 1 water','tp @e[tag=diver] @e[tag=victim,limit=1]')
    bench.sprint(45)
    puff = single(bench,'puff')
    require(puff['consumed']==puff['bites']=='0' and condition(bench,'if entity @e[tag=puff,nbt={PuffState:2}]'),puff)
    for _ in range(6):
        diver = single(bench,'diver')
        if int(diver['bites']):
            break
        bench.sprint(10)
    require(0<int(diver['bites']) and int(diver['consumed'])==int(diver['nutrition'])>0,diver)
    for _ in range(10):
        surface = single(bench,'air')
        if int(surface['air'])>140:
            break
        bench.sprint(5)
    require(int(surface['air'])>140 and float(surface['y'])>float(first['air']['y']),surface)
    return dict(first=first,puffer=puff,drowned=diver,surface=surface)


def school(bench):
    bench.query('fill -4 229 -2 4 232 2 stone','fill -3 230 -1 3 231 1 water',
                *(spawn('cod',x,'school',y=230) for x in (-1,0,1)))
    def together():
        for _ in range(10):
            bench.sprint(60)
            group = read(bench,'school')
            if len(group)==3 and any(m['follower']=='true' for m in group):
                return group
        raise ValueError(group)
    start = together()
    bench.query(spawn('axolotl',-3,'threat','NoAI:1b,',230))
    bench.sprint(12)
    panic = read(bench,'school')
    require(len(panic)==3 and all(m['goal']=='flee' and m['seen']=='axolotl' for m in panic),panic)
    bench.query('kill @e[tag=threat]')
    back = together()
    require({m['lineage'] for m in start}=={m['lineage'] for m in back},back)
    return dict(start=start,panic=panic,back=back)


def bucket_regions(bench):
    return regions(bench, BUCKETS, [(-1, -1), (-1, 0), (0, -1), (0, 0)])


def capture(bench):
    bench.query('kill @e[type=!player]')
    bench.sprint(25)
    bench.query('kill @e[type=item]','jepa rebirth chance 100')
    for kind,x in BUCKETS.items():
        bench.query(f'setblock {x} 189 0 dispenser[facing=up]',f'setblock {x} 190 0 water',
                    seeded(kind,x,f'Variant:{VARIANT},' if kind=='tropical_fish' else ''))
    bench.query('execute as @e[tag=subject] run jepa needs 31 21',
                spawn('tropical_fish',36,'donor'),'kill @e[tag=donor]')
    original = snapshot(bench)
    require(len(original['entities'])==len(BUCKETS) and original['pending']==1,original)
    check_prey(bench,original)
    original['regions'] = bucket_regions(bench)
    bench.query('execute as @e[tag=subject] run waterprobe catch')
    for x in BUCKETS.values():
        require(condition(bench,f'if data block {x} 189 0 Items[0]'),x)
        bench.query(f'setblock {x} 190 0 air')
    bench.query('fill 35 189 -1 37 191 1 stone','setblock 36 190 0 air','setblock 36 189 0 dispenser[facing=up]',
                'item replace block 36 189 0 container.0 from block -12 189 0 container.0')
    stored = snapshot(bench)
    require(not stored['entities'] and all(original[k]==stored[k] for k in ('deaths','pending','reborn','births')),stored)
    stored['regions'] = bucket_regions(bench)
    for kind in BUCKETS:
        delta(original['regions'][kind], stored['regions'][kind], live=-1, bucket_in=1)
    return dict(original=original,stored=stored)


def run(bench):
    return dict(probe_sha256=hashlib.sha256(PROBE.read_bytes()).hexdigest(),feeding=feed(bench),
                tasks=priorities(bench),school=school(bench),buckets=capture(bench))


def after(bench, state):
    before = state['buckets']['original']
    stored = bucket_regions(bench)
    for kind in BUCKETS:
        delta({}, stored[kind])
    bench.query(*(f'setblock {x} 188 0 redstone_block' for x in BUCKETS.values()))
    bench.sprint(7)
    live = snapshot(bench)
    require(len(live['entities'])==len(BUCKETS) and live['pending']==1 and live['reborn']==0,live)
    for kind in BUCKETS:
        changed(one(before,kind),live,kind)
    check_prey(bench,live)
    require(condition(bench,f'if entity @e[type=tropical_fish,nbt={{Variant:{VARIANT}}}]'),live)
    live['regions'] = bucket_regions(bench)
    for kind in BUCKETS:
        delta(stored[kind], live['regions'][kind], adjacent=True, live=1, bucket_out=1)
    bench.query('setblock 36 188 0 redstone_block')
    bench.sprint(7)
    copied = snapshot(bench)
    extra, = [v for k,v in copied['entities'].items() if k not in live['entities']]
    require(extra['species']=='tropical_fish' and extra['nutrition']=='0' and extra['life']=='1'
            and copied['pending']==1 and copied['reborn']==0 and condition(bench,
                'if entity @e[type=tropical_fish,nbt={"fabric:attachments":{"mc_jepa_nano:prey_v1":12000}}]'),copied)
    bench.query('jepa rebirth chance 0')
    regions_after_copy = bucket_regions(bench)
    for kind in BUCKETS:
        delta(live['regions'][kind], regions_after_copy[kind], adjacent=True,
              **(dict(live=1, spawn=1) if kind == 'tropical_fish' else {}))
    return dict(released=live,copy=extra,regions_after_copy=regions_after_copy)
