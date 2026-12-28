"""Isolated flower, hive, seed, water and fish trials for ecology_stages.py."""

if __package__:
    from .ecology_population import fields, require
    from .region_check import delta, regions
else:
    from ecology_population import fields, require
    from region_check import delta, regions


HIVE = '-39 190 0'
BEE = 'type=bee'
POOL = 'type=axolotl,tag=pool'
PARENTS = 'type=axolotl,tag=pair'
CHILD = 'type=axolotl,tag=!pair,tag=!pool'


def spawn(kind, x, tag, extra='', y=190):
    return (f'summon {kind} {x+.5} {y} 0.5 '
            f'{{{extra}PersistenceRequired:1b,Tags:["{tag}"]}}')


def actors(bench, selector):
    rows = bench.query(f'execute as @e[{selector}] run jepa inspect')
    keys = ('species', 'lineage', 'life', 'parent_a', 'parent_b', 'age_ticks', 'goal', 'visits',
            'nectar', 'hive', 'last_meal', 'hits', 'bites', 'consumed', 'nutrition', 'ready_at')
    return [{k: v for k, v in fields(r).items() if k in keys} for r in rows if r.startswith('id=')]


def one(bench, selector):
    rows = actors(bench, selector)
    require(len(rows) == 1, (selector, rows))
    return rows[0]


def condition(bench, clause):
    return any(r.startswith('ecology=on ') for r in bench.query(f'execute {clause} run jepa ecology'))


def totals(bench):
    total, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    return {key: int(total[key]) for key in ('food_used', 'births', 'native_births', 'deaths', 'reborn')}


def debit(bench, x, kind):
    stock, = [fields(r) for r in bench.query(f'execute positioned {x} 190 0 run jepa ecology stock {kind} 0')
              if r.startswith('stock=')]
    require(stock['patches'] == '1', stock)
    return int(stock['capacity']) - int(stock['remaining'])


def inside(bench):
    return condition(bench, f'if data block {HIVE} bees[0] unless data block {HIVE} bees[1] '
                            'unless entity @e[type=bee]')


def hive_region(bench):
    return regions(bench, ['bee'], [(-1, -1), (-1, 0)])['bee']


def pollinate(bench):
    # Start beyond bite reach. Delay hive placement to observe the first completed
    # visit even if the bee could otherwise disappear into the hive immediately.
    start = hive_region(bench)
    bench.query('time set noon', 'weather clear', 'fill -45 189 -2 -39 193 2 stone hollow',
                'setblock -40 189 0 dirt', 'setblock -40 190 0 dandelion',
                spawn('bee', -43, 'worker', y=191), 'execute as @e[type=bee] run jepa needs 90 0')
    bench.sprint(1)
    seeking = one(bench, BEE)
    require(seeking['goal'] == 'forage' and seeking['consumed'] == '0', seeking)
    for _ in range(40):
        bench.sprint(10)
        bee = one(bench, BEE)
        if bee['nectar'] == 'true':
            break
    used = int(bee['consumed'])
    require(bee['nectar'] == 'true' and bee['visits'] == '1' and bee['last_meal'] == 'block'
            and bee['lineage'] == seeking['lineage'] and 0 < used == int(bee['nutrition'])
            == debit(bench, -40, 'bee') == totals(bench)['food_used'], bee)
    bench.sprint(30)
    carried = one(bench, BEE)
    require(carried['consumed'] == bee['consumed'] and carried['visits'] == '1', carried)
    flying = hive_region(bench)
    delta(start, flying, adjacent=True, live=1, spawn=1)
    bench.query('setblock -40 190 0 air', f'setblock {HIVE} beehive[facing=west]')
    for _ in range(20):
        bench.sprint(25)
        if inside(bench):
            break
    else:
        raise ValueError(('bee did not enter hive', actors(bench, BEE)))
    require(totals(bench)['food_used'] == used, totals(bench))
    stored = hive_region(bench)
    delta(flying, stored, adjacent=True, live=-1, hive_in=1)
    return dict(seeking=seeking, collected=bee, in_hive=True, regions=dict(flying=flying, stored=stored))


def small_meals(bench):
    bench.query('fill -25 189 -1 -23 193 1 stone hollow', spawn('parrot', -24, 'bird'),
                'summon item -23.5 190 0.5 {Item:{id:"minecraft:wheat_seeds",count:1},PickupDelay:0s}',
                'fill -9 189 -1 -7 191 1 stone', 'setblock -8 190 0 water', spawn('tadpole', -8, 'larva'),
                'execute as @e[tag=bird] run jepa needs 90 0',
                'execute as @e[tag=larva] run jepa needs 90 0')
    bench.sprint(65)
    bird = one(bench, 'tag=bird')
    larva = one(bench, 'tag=larva')
    require(bird['last_meal'] == 'item' and bird['nutrition'] == bird['consumed'] == '3000'
            and condition(bench, 'unless entity @e[type=item]'), bird)
    require(larva['last_meal'] == 'block' and 0 < int(larva['consumed']) == int(larva['nutrition'])
            == debit(bench, -8, 'tadpole') and condition(bench, 'if block -8 190 0 water'), larva)
    return dict(bird=bird, larva=larva)


def family(bench):
    # Each parent must hunt its own cod before the two water cells are joined.
    bench.query('fill 14 189 -1 18 191 1 stone')
    for x in (15, 17):
        bench.query(f'setblock {x} 190 0 water', spawn('axolotl', x, 'pair'),
                    spawn('cod', x, 'meal', 'NoAI:1b,'))
    bench.query('execute as @e[tag=pair] run jepa needs 90 0')
    bench.sprint(80)
    fed = actors(bench, PARENTS)
    require(len(fed) == 2 and all(a['consumed'] == a['nutrition'] == '6000' and a['bites'] == '2'
                                  for a in fed) and condition(bench, 'unless entity @e[tag=meal]'), fed)
    bench.query('setblock 16 190 0 water')
    for _ in range(8):
        bench.sprint(60)
        if actors(bench, CHILD):
            break
    paid = actors(bench, PARENTS)
    baby = one(bench, CHILD)
    require(len(paid) == 2 and all(a['nutrition'] == '0' and int(a['ready_at']) > 0 for a in paid)
            and {a['lineage'] for a in paid} == {a['lineage'] for a in fed} == {baby['parent_a'], baby['parent_b']}
            and baby['lineage'] not in (baby['parent_a'], baby['parent_b']) and int(baby['age_ticks']) < 0
            and baby['life'] == '1' and baby['nutrition'] == '0', (paid, baby))
    return dict(fed=fed, parents=paid, baby=baby)


def shared_fish(bench):
    # Keep the same fish alive across reload. A fifth successful hit is evidence
    # of real demand beyond the four paid bites, including invulnerability gaps.
    bench.query('fill 31 189 -1 33 191 1 stone', 'setblock 32 190 0 water',
                spawn('cod', 32, 'shared', 'NoAI:1b,attributes:[{id:"minecraft:max_health",base:120d}],Health:120f,'),
                spawn('axolotl', 32, 'pool', 'Age:6000,'),
                'execute as @e[tag=pool] run jepa needs 100 0')
    # Stagger attacks past the fish's invulnerability window so both make paid hits.
    bench.sprint(11)
    bench.query(spawn('axolotl', 32, 'pool', 'Age:6000,'),
                'execute as @e[tag=pool] run jepa needs 100 0')
    bench.sprint(180)
    hunters = actors(bench, POOL)
    require(len(hunters) == 2 and all(0 < int(a['nutrition']) == int(a['consumed']) for a in hunters)
            and sum(int(a['consumed']) for a in hunters) == 12000
            and sum(int(a['hits']) for a in hunters) > 4 and sum(int(a['bites']) for a in hunters) == 4
            and condition(bench, 'if entity @e[tag=shared]'), hunters)
    return hunters


def before(bench):
    bee = pollinate(bench)
    meals = small_meals(bench)
    brood = family(bench)
    hunters = shared_fish(bench)
    expected = 24000 + int(bee['collected']['nutrition']) + sum(int(a['consumed']) for a in meals.values())
    tally = totals(bench)
    require(inside(bench) and tally == dict(food_used=expected, births=1, native_births=0, deaths=0, reborn=0), tally)
    return dict(bee=bee, meals=meals, brood=brood, hunters=hunters, totals=tally)


def after(bench, state):
    require(inside(bench), 'expected one stored bee after restart')
    stored = hive_region(bench)
    delta({}, stored)
    require(one(bench, CHILD)['lineage'] == state['brood']['baby']['lineage'], state['brood'])
    original = {a['lineage']: a['nutrition'] for a in state['hunters']}
    bench.sprint(120)
    hunters = actors(bench, POOL)
    require({a['lineage']: a['nutrition'] for a in hunters} == original
            and sum(int(a['hits']) for a in hunters) > 0 and all(a['consumed'] == '0' for a in hunters)
            and condition(bench, 'if entity @e[tag=shared]'), hunters)
    # A bee carrying nectar normally waits 2400 ticks before its daylight exit.
    bench.query('time set noon', 'weather clear')
    for _ in range(26):
        bench.sprint(100)
        if actors(bench, BEE):
            break
    bee = one(bench, BEE)
    collected = state['bee']['collected']
    require(all(bee[k] == collected[k] for k in ('lineage', 'life', 'nutrition'))
            and bee['nectar'] == 'false' and bee['consumed'] == '0'
            and condition(bench, f'unless data block {HIVE} bees[0] unless block {HIVE} beehive[honey_level=0]'),
            bee)
    tally = totals(bench)
    require(tally['births'] == tally['native_births'] == tally['reborn'] == tally['deaths'] == 0, tally)
    released = hive_region(bench)
    delta(stored, released, adjacent=True, live=1, hive_out=1)
    return dict(released=bee, hunters=hunters, totals=tally, regions=released)
