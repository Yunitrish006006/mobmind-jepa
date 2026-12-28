"""Observe the last paid bite in isolated pens with random ticks disabled."""
from ecology_population import CAPACITY, fields, require
from stage_flight import condition, totals
from stage_grass import inspect, spawn


def stock(bench, x, y, kind, patches=1):
    rows = bench.query(f'execute positioned {x} {y} 0 run jepa ecology stock {kind} 0')
    patch, = [fields(r) for r in rows if r.startswith('stock=')]
    require(int(patch['patches']) == patches and int(patch['capacity']) == patches*CAPACITY, patch)
    return int(patch['remaining'])


def run(bench):
    def block(x, y, name):
        require(condition(bench, f'if block {x} {y} 0 {name}'), (x, y, name))

    def pen(x, tag, kind, base, plant=None, water=0):
        r = 2 if kind == 'turtle' else 1
        bench.query(f'fill {x-r} 189 {-r} {x+r} 193 {r} stone hollow',
                    f'setblock {x} 189 0 {base}')
        if water:
            bench.query(f'fill {x-r+1} 190 {1-r} {x+r-1} {189+water} {r-1} water')
        if plant and plant.startswith('tall_'):
            bench.query(f'setblock {x} 190 0 {plant}[half=lower] strict',
                        f'setblock {x} 191 0 {plant}[half=upper] strict')
        elif plant:
            if plant.startswith('cave_vines'):
                bench.query(f'setblock {x} 191 0 stone')
            bench.query(f'setblock {x} 190 0 {plant}')
        bench.query(spawn(kind, x, tag))

    def amounts(tag):
        animals = inspect(bench, 'tag='+tag)
        require(animals and all(0 < int(a['consumed']) == int(a['nutrition']) for a in animals),
                (tag, animals))
        return {a['species']: int(a['consumed']) for a in animals}

    bench.query('gamerule minecraft:mob_griefing true')
    pen(-42, 'shared', 'cow', 'grass_block')
    bench.query(spawn('sheep', -42, 'shared'))
    # Each other pen has one animal and one food position. The last three
    # model plankton, nectar and insects. All three habitats must survive.
    cases = {
        'crop': (-34, 'pig', 'farmland', 'carrots[age=7]', 0, 'carrots[age=0]'),
        'bush': (-26, 'fox', 'dirt', 'sweet_berry_bush[age=3]', 0, 'sweet_berry_bush[age=1]'),
        'vine': (-18, 'fox', 'stone', 'cave_vines[berries=true]', 0, 'cave_vines[berries=false]'),
        'grass': (-10, 'sheep', 'dirt', 'short_grass', 0, 'air'),
        'tall': (-2, 'sheep', 'dirt', 'tall_grass', 0, 'air'),
        'sea': (6, 'turtle', 'stone', 'seagrass', 1, 'water[level=0]'),
        'tall_sea': (14, 'turtle', 'stone', 'tall_seagrass', 2, 'water[level=0]'),
        'plankton': (22, 'tadpole', 'stone', 'water', 0, 'water'),
        'nectar': (30, 'bee', 'dirt', 'dandelion', 0, 'dandelion'),
        'bugs': (38, 'armadillo', 'dirt', 'short_grass', 0, 'short_grass'),
    }
    for tag, (x, kind, base, plant, water, _) in cases.items():
        pen(x, tag, kind, base, plant, water)
    hungry = 'execute as @e[type=!player,type=!item] run jepa needs 100 0'
    bench.query(hungry)
    bench.sprint(25)
    partial = {}
    block(-42, 189, 'grass_block')
    for tag, (x, kind, _, plant, _, _) in cases.items():
        paid = partial[tag] = amounts(tag)[kind]
        block(x, 190, plant)
        require(0 < paid < CAPACITY and stock(bench, x, 190, kind) == CAPACITY-paid, (tag, paid))
        if plant.startswith('tall_'):
            block(x, 191, plant+'[half=upper]')
            require(stock(bench, x, 191, kind) == CAPACITY-paid, (tag, paid))

    # Renew demand before any animal becomes satiated. No time for regrowth
    # between bites, even when both grazers compete for the same final one.
    bench.query(hungry)
    bench.sprint(60)
    shared = amounts('shared')
    require(set(shared) == {'cow', 'sheep'} and sum(shared.values()) == CAPACITY, shared)
    block(-42, 189, 'dirt')
    require(stock(bench, -42, 189, 'cow', 0) == 0, shared)
    final = {}
    for tag, (x, kind, _, plant, _, result) in cases.items():
        paid = final[tag] = amounts(tag)[kind]
        require(paid == CAPACITY, (tag, paid))
        block(x, 190, result)
        require(stock(bench, x, 190, kind, int(result == plant)) == 0, tag)
        if plant.startswith('tall_'):
            block(x, 191, result)
    require(condition(bench, 'unless entity @e[type=item]'), 'unexpected harvest drops')
    bench.query('setblock -42 189 0 grass_block', 'setblock -34 190 0 carrots[age=7]')
    require(stock(bench, -42, 189, 'sheep') < CAPACITY//4 and stock(bench, -34, 190, 'pig') == 0,
            'premature refill')

    bench.query('gamerule minecraft:mob_griefing false')
    pen(44, 'protected', 'pig', 'farmland', 'beetroots[age=3]')
    for ticks in (30, 55):
        bench.query('execute as @e[tag=protected] run jepa needs 100 0')
        bench.sprint(ticks)
    protected = amounts('protected')['pig']
    block(44, 190, 'beetroots[age=3]')
    require(protected == CAPACITY and stock(bench, 44, 190, 'pig') == 0, protected)
    require(amounts('shared') == shared and amounts('crop')['pig'] == CAPACITY, 'debt bypass')
    used = totals(bench)['food_used']
    require(used == sum(final.values()) + sum(shared.values()) + protected, used)
    return dict(partial=partial, depleted=final, shared=shared, protected=protected, food_used=used)
