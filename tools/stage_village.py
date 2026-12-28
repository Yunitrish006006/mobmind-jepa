"""Stage 2. Exercise real farmer, villager, golem and breeding AI on the frozen server."""

if __package__:
    from .ecology_population import fields, require
    from .ecology_species import family
else:
    from ecology_population import fields, require
    from ecology_species import family


def inspect(bench, selector):
    keys = ('lineage', 'life', 'parent_a', 'parent_b', 'traits', 'age_ticks', 'nutrition',
            'consumed', 'hunger', 'inventory_food', 'bed', 'sleeping', 'activity', 'job',
            'driver', 'goal', 'breed_target', 'trading')
    rows = bench.query(f'execute as @e[{selector}] run jepa inspect')
    return [{k: v for k, v in fields(row).items() if k in keys} for row in rows if row.startswith('id=')]


def totals(bench):
    row, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    return {k: int(row[k]) for k in ('births', 'native_births', 'food_used', 'deaths')}


def confirm(bench, predicate):
    rows = bench.query(f'execute {predicate} run jepa ecology')
    require(any(r.startswith('ecology=on ') for r in rows), predicate)


def guard_and_meal(bench):
    start = totals(bench)
    bench.query('fill -22 244 -3 -14 249 3 stone hollow',
                'summon iron_golem -19 245 0 {Tags:["guard"]}',
                'summon zombie -17 245 0 {Tags:["intruder"],Health:1.0f,PersistenceRequired:1b}')
    confirm(bench, 'if entity @e[tag=guard] if entity @e[tag=intruder]')
    require(not inspect(bench, 'tag=guard'), 'golem managed')
    bench.sprint(160)
    confirm(bench, 'if entity @e[tag=guard] unless entity @e[tag=intruder]')
    after = totals(bench)
    require(after['food_used'] == start['food_used'] and after['deaths'] == start['deaths']+1, (start, after))

    bench.query('fill 16 244 -2 20 249 2 stone hollow',
                'summon villager 18.5 245 0.5 {Tags:["eater"],Inventory:[{id:"minecraft:bread",count:1}]}',
                'execute as @e[tag=eater] run jepa needs 90 0')
    initial, = inspect(bench, 'tag=eater')
    require(initial['inventory_food'] == '4' and initial['nutrition'] == '0', initial)
    bench.sprint(80)
    eater, = inspect(bench, 'tag=eater')
    require(eater['inventory_food'] == '0' and eater['nutrition'] == eater['consumed'] == '2000'
            and totals(bench)['food_used'] == after['food_used']+2000, eater)
    return dict(guard_before=start, guard_after=after, bread_before=initial, bread_after=eater)


def restock(bench):
    # No players on the benchmark server. Supply an exhausted trade and verify
    # that the same offer returns to stock at a real workstation.
    bench.query('time set noon', 'fill -2 244 -2 2 249 2 stone hollow', 'setblock 1 245 0 composter',
                'summon villager 0.5 245 0.5 {Tags:["seller"],Xp:1,'
                'VillagerData:{profession:"minecraft:farmer",type:"minecraft:plains",level:1},'
                'Offers:{Recipes:[{buy:{id:"minecraft:wheat",count:17},sell:{id:"minecraft:emerald",count:1},'
                'uses:1,maxUses:1}]}}')
    offer = 'entity @e[tag=seller,limit=1] Offers.Recipes'
    confirm(bench, f'if data {offer}[{{uses:1}}]')
    bench.sprint(1200)
    actor, = inspect(bench, 'tag=seller')
    require(actor['job'] == 'true' and actor['driver'] == 'native' and actor['consumed'] == '0', actor)
    confirm(bench, f'if data {offer}[{{buy:{{id:"minecraft:wheat",count:17}},sell:{{id:"minecraft:emerald"}}}}] '
                   f'unless data {offer}[{{uses:1}}]')
    return dict(seller=actor, exhausted_before=True, replenished=True)


def beds(x, count):
    for column in range(x-1, x-1+count):
        yield f'setblock {column} 190 -1 red_bed[part=foot,facing=north]'
        yield f'setblock {column} 190 -2 red_bed[part=head,facing=north]'


def pair(x):
    return f'type=villager,x={x-2},y=190,z=-2,dx=4,dy=3,dz=4'


def village(bench):
    # Both couples own two beds. Only one has a spare reachable within 48 blocks.
    bench.query('time set midnight')
    for x, count in ((-36, 2), (36, 3)):
        bench.query(f'fill {x-3} 189 -3 {x+3} 194 3 stone hollow', *beds(x, count),
                    *(f'summon villager {x+offset} 190 0.5 '
                      '{Tags:["founder"],Inventory:[{id:"minecraft:carrot",count:12}]}' for offset in (-.5, .5)))
    bench.sprint(700)
    parents = inspect(bench, pair(36))
    control = inspect(bench, pair(-36))
    require(len(parents) == len(control) == 2 and all(
        p['bed'] == 'true' and p['inventory_food'] == '12' for p in parents+control), (parents, control))
    require(any(p['sleeping'] == 'true' for p in parents+control), (parents, control))
    # Sharing 28 carrots leaves 24 with the donor. The recipient gets four,
    # below breeding eligibility. Pickup and sharing must not supply nutrition.
    # Command NBT resets CanPickUpLoot to false unless explicitly restored.
    bench.query('fill -2 189 -1 2 194 1 stone hollow', 'setblock -1 190 0 composter',
                'summon villager 0.5 190 0.5 {Tags:["donor"],Inventory:[{id:"minecraft:carrot",count:28}]}',
                'summon villager 1.5 190 0.5 {Tags:["recipient"],CanPickUpLoot:1b}',
                'execute as @e[tag=founder] run jepa needs 10 0')
    before = totals(bench)
    for i in range(6):
        bench.query('time set day')
        bench.sprint(400)
        full = inspect(bench, pair(-36))
        result = inspect(bench, pair(36))
        donor, = inspect(bench, 'tag=donor')
        recipient, = inspect(bench, 'tag=recipient')
        if len(result) == 3 and all(v['inventory_food'] == '0' for v in full) and recipient['inventory_food'] == '4':
            break
    require(donor['inventory_food'] == '24' and recipient['inventory_food'] == '4'
            and donor['consumed'] == recipient['consumed'] == '0', (donor, recipient))
    confirm(bench, 'unless entity @e[type=item,x=-2,y=189,z=-1,dx=4,dy=5,dz=2]')
    require(len(full) == 2 and all(v['age_ticks'] == '0' for v in full), full)
    require(len(result) == 3, (parents, result))
    birth = family(parents, result)
    require(birth['child']['bed'] == 'true' and all(int(v['age_ticks']) > 0 for v in birth['parents']), birth)
    adults = full + birth['parents']
    require(all(v['inventory_food'] == '0' and int(v['consumed']) > 0 for v in adults), adults)
    after = totals(bench)
    require(after['births'] == before['births'] and after['native_births'] == before['native_births']+1
            and after['food_used']-before['food_used'] == sum(int(v['consumed']) for v in adults), (before, after, adults))
    return dict(full_beds=full, spare_bed=birth, sharing=[donor, recipient],
                before=before, after=after, ticks=(i+1)*400)


def run(bench):
    try:
        return dict(guard_and_meal=guard_and_meal(bench), trades=restock(bench), village=village(bench))
    finally:
        bench.query('time set midnight')
