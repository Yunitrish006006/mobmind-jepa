"""Stage 2. Compare feeding and combat in enclosed, dark rooms on a hard server."""
if __package__:
    from .ecology_population import fields, require
else:
    from ecology_population import fields, require


def actor(bench, tag):
    rows = bench.query(f'execute as @e[tag={tag}] run jepa inspect')
    found = [fields(r) for r in rows if r.startswith('id=')]
    require(len(found) == 1, (tag, rows))
    keys = ('species', 'lineage', 'hp', 'hits', 'bites', 'damage', 'hunger', 'nutrition', 'consumed',
            'last_meal', 'eat_ticks', 'controller', 'curing', 'tamed', 'sitting')
    return {k: found[0][k] for k in keys if k in found[0]}


def used(bench):
    totals, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    return int(totals['food_used'])


def unfed(mob):
    require(mob['nutrition'] == mob['consumed'] == mob['bites'] == '0' and mob['last_meal'] == 'none', mob)


def spawn(kind, x, y, tag, nbt=''):
    return (f'summon {kind} {x+.5} {y} 0.5 '
            f'{{{nbt}PersistenceRequired:1b,Tags:["{tag}"]}}')


def hungry(tag):
    return f'execute as @e[tag={tag}] run jepa needs 90 0'


def predators(bench):
    # Keep each pair in a three-block corridor. Only the central wall changes.
    pens = {
        'husk': (-36, 'husk', 'villager', ''),
        'frost': (-22, 'frostbite', 'villager', ''),
        'infected': (-8, 'zombie_villager', 'villager', ''),
        'curing': (6, 'zombie_villager', 'villager', 'ConversionTime:5000,'),
        'stray': (20, 'cat', 'rabbit', ''),
        'pet': (34, 'cat', 'rabbit', 'Sitting:1b,'),
    }
    before = used(bench)
    for tag, (x, kind, victim, nbt) in pens.items():
        bench.query(f'fill {x-2} 219 -1 {x+2} 222 1 stone hollow', f'fill {x} 220 0 {x} 221 0 stone',
                    spawn(kind, x-1, 220, tag, nbt), spawn(victim, x+1, 220, tag+'_target'), hungry(tag))
    # A real resolvable owner, as in skills_test.py. No player login is needed.
    bench.query(spawn('armor_stand', 33, 223, 'owner'),
                'data modify entity @e[tag=pet,limit=1] Owner set from entity @e[tag=owner,limit=1] UUID')
    bench.sprint(60)
    blocked = {tag: actor(bench, tag) for tag in pens}
    for mob in blocked.values():
        unfed(mob)
        require(mob['hits'] == '0', mob)
    require(used(bench) == before, blocked)
    require(blocked['pet']['tamed'] == blocked['pet']['sitting'] == blocked['curing']['curing'] == 'true'
            and blocked['stray']['tamed'] == blocked['infected']['curing'] == 'false', blocked)
    targets = {tag: actor(bench, tag+'_target') for tag in ('pet', 'curing')}
    bench.query(*(f'fill {x} 220 0 {x} 221 0 air' for x, *_ in pens.values()))
    hunters = ('husk', 'frost', 'infected', 'stray')
    for attempt in range(8):
        bench.sprint(30)
        opened = {tag: actor(bench, tag) for tag in pens}
        if attempt >= 2 and all(int(opened[tag]['bites']) for tag in hunters):
            break
    for tag in hunters:
        mob = opened[tag]
        require(mob['lineage'] == blocked[tag]['lineage'] and int(mob['hits']) >= int(mob['bites']) > 0
                and 0 < int(mob['nutrition']) == int(mob['consumed']) <= min(12000, 3000*int(mob['bites'])), mob)
    for tag, old in targets.items():
        mob = opened[tag]
        unfed(mob)
        target = actor(bench, tag+'_target')
        require(mob['hits'] == '0' and target['lineage'] == old['lineage'] and target['hp'] == old['hp'], (mob, target))
    require(opened['pet']['tamed'] == opened['pet']['sitting'] == opened['curing']['curing'] == 'true', opened)
    delta = used(bench)-before
    require(delta == sum(int(m['consumed']) for m in opened.values()), (delta, opened))
    bench.query('kill @e[x=-40,y=219,z=-1,dx=80,dy=7,dz=2,type=!player]')
    bench.sprint(25)
    return dict(blocked=blocked, opened=opened, open_ticks=(attempt+1)*30, food_used=delta)


def insects(bench):
    pens = {'grass': (-24, 'spider'), 'web': (0, 'cave_spider'), 'carrion': (24, 'spider')}
    before = used(bench)
    for tag, (x, kind) in pens.items():
        bench.query(f'fill {x-3} 199 -2 {x+3} 203 2 stone hollow', f'fill {x} 200 -1 {x} 202 1 stone',
                    spawn(kind, x-1.5, 200, tag), hungry(tag))
    bench.query('setblock -23 199 0 dirt', 'setblock -23 200 0 short_grass', 'setblock 1 200 0 cobweb',
                'summon item 25.5 200 0.5 {Tags:["scrap"],PickupDelay:0s,Item:{id:"minecraft:rotten_flesh",count:1}}')
    bench.sprint(40)
    blocked = {tag: actor(bench, tag) for tag in pens}
    for mob in blocked.values():
        unfed(mob)
    require(used(bench) == before and bench.query('execute if entity @e[tag=scrap] run jepa ecology'), blocked)
    for tag, (x, _) in pens.items():
        bench.query(f'fill {x} 200 -1 {x} 202 1 air', f'tp @e[tag={tag}] {x+.5} 200 0.5')
    bench.sprint(40)
    opened = {tag: actor(bench, tag) for tag in pens}
    stock = {}
    for tag, (x, kind) in pens.items():
        mob = opened[tag]
        require(mob['lineage'] == blocked[tag]['lineage'] and 0 < int(mob['nutrition']) == int(mob['consumed'])
                and mob['hits'] == mob['bites'] == '0', mob)
        if tag == 'carrion':
            require(mob['last_meal'] == 'item' and mob['consumed'] == '3000'
                    and bench.query('execute unless entity @e[tag=scrap] run jepa ecology'), mob)
        else:
            values = bench.query(f'execute positioned {x+1} 200 0 run jepa ecology stock {kind} 0')
            patch, = [fields(r) for r in values if r.startswith('stock=')]
            stock[tag] = int(patch['remaining'])
            require(mob['last_meal'] == 'block' and patch['patches'] == '1'
                    and 0 < int(patch['capacity'])-stock[tag] <= int(mob['consumed']), (mob, patch))
    delta = used(bench)-before
    require(delta == sum(int(m['consumed']) for m in opened.values()), (delta, opened))
    bench.query('kill @e[x=-28,y=199,z=-2,dx=56,dy=5,dz=4,type=!player]')
    bench.sprint(25)
    return dict(blocked=blocked, opened=opened, remaining=stock, food_used=delta)


def venom(bench):
    # Provoke retaliation once. Only vanilla's successful cave spider bite can
    # apply poison here. Follow its victim after separating the two again.
    before = used(bench)
    bench.query('fill -2 239 -1 2 242 1 stone hollow', spawn('cave_spider', -1, 240, 'venom'),
                spawn('villager', 1, 240, 'provoker'), hungry('venom'))
    bench.sprint(5)
    bench.query('damage @e[tag=venom,limit=1] 1 minecraft:mob_attack by @e[tag=provoker,limit=1]')
    for _ in range(24):
        bench.sprint(5)
        spider = actor(bench, 'venom')
        if int(spider['hits']):
            break
    unfed(spider)
    require(int(spider['hits']) > 0 and bench.query('execute if data entity @e[tag=provoker,limit=1] '
            'active_effects[{id:"minecraft:poison"}] run jepa ecology'), spider)
    bitten = actor(bench, 'provoker')
    bench.query('tp @e[tag=venom] -0.5 240 0.5', 'tp @e[tag=provoker] 1.5 240 0.5', 'fill 0 240 0 0 241 0 stone')
    bench.sprint(60)
    final = actor(bench, 'venom')
    poisoned = actor(bench, 'provoker')
    unfed(final)
    require(used(bench) == before and final['hits'] == spider['hits']
            and float(poisoned['hp']) < float(bitten['hp']), (final, bitten, poisoned))
    return dict(spider=spider, after=final, bitten=bitten, poisoned=poisoned)


def run(bench):
    return dict(predators=predators(bench), insects=insects(bench), venom=venom(bench))
