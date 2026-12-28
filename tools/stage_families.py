"""Observe seven autonomous pairs from their first meal through courtship and birth."""
from ecology_population import COOLDOWN, fields, require
from ecology_species import family
from stage_grass import spawn
from stage_land import actors, hunger
from stage_nether import IMMUNE
from stage_transitions import region_counts, region_events

# Keep warped fungi outside the hoglins' eight-block repellent scan.
PENS = {'hoglin': -36, 'goat': -24, 'mooshroom': -12, 'armadillo': 0,
        'ocelot': 12, 'camel': 24, 'strider': 36}


def prepare_pen(bench, kind, x):
    extra = ''
    if kind == 'strider':
        # Lava channel with a low bank. Each fungus is visible from the
        # adjacent source block, but the adults cannot walk out onto cold land.
        bench.query(f'fill {x-2} 188 -1 {x+2} 194 2 stone',
                    f'fill {x-1} 190 0 {x+1} 193 0 air',
                    f'fill {x-1} 189 0 {x+1} 189 0 lava',
                    f'fill {x-1} 189 1 {x+1} 189 1 warped_nylium',
                    f'fill {x-1} 190 1 {x+1} 190 1 warped_fungus')
    elif kind == 'camel':
        # Two separate stems, each two blocks from its standing adult.
        extra = f'LastPoseTick:{bench.game_time()-60}L,'
        bench.query(f'fill {x-3} 189 -2 {x+3} 194 4 stone hollow')
        for pos in (x-1, x+1):
            bench.query(f'setblock {pos} 188 2 stone', f'setblock {pos} 189 2 sand',
                        f'setblock {pos} 190 2 cactus')
    else:
        bench.query(f'fill {x-3} 189 -2 {x+3} 194 2 stone hollow')
        if kind == 'ocelot':
            for pos in (x-1, x+1):
                bench.query(f'summon item {pos+.5} 190 0.5 {{Item:{{id:"minecraft:cod",count:3}}}}')
        else:
            base, plant = {'goat': ('grass_block', None), 'mooshroom': ('mycelium', None),
                           'armadillo': ('dirt', 'short_grass'), 'hoglin': ('crimson_nylium', 'crimson_fungus')}[kind]
            bench.query(f'fill {x-2} 189 -1 {x+2} 189 1 {base}')
            if plant:
                bench.query(f'fill {x-2} 190 -1 {x+2} 190 1 {plant}')
            if kind == 'hoglin':
                # The stage runs in the overworld. Prevent adult conversion.
                extra = IMMUNE
    bench.query(*(spawn(kind, pos, 'breeder', extra) for pos in (x-1, x+1)))


def pairs(bench):
    adults = actors(bench, 'tag=breeder')
    groups = {kind: [p for p in adults if p['species'] == kind] for kind in PENS}
    require(all(len(pair) == 2 for pair in groups.values()), groups)
    return groups


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false')
    baseline = region_counts(bench, PENS)
    for kind, x in PENS.items():
        prepare_pen(bench, kind, x)
    bench.query(hunger('breeder'))
    initial = pairs(bench)
    require(all(p['parent_a'] == p['parent_b'] == 'none' and float(p['hunger']) == 90
                and p['age_ticks'] == p['consumed'] == p['nutrition'] == p['ready_at'] == '0'
                for pair in initial.values() for p in pair), initial)
    founders_by_region = region_counts(bench, PENS)
    arrivals = region_events(baseline, founders_by_region, {k: dict(spawn=2) for k in PENS},
                             {k: len(pair) for k, pair in initial.items()})

    # Sample faster than the 60-tick contact requirement. Finish before a
    # newborn hoglin could convert in the overworld.
    start = bench.game_time()
    court = {}
    for _ in range(8):
        bench.sprint(35)
        for kind, pair in pairs(bench).items():
            if kind not in court and all(p['goal'] == 'court' and int(p['courting']) > 0 for p in pair):
                court[kind] = pair

    result = {}
    for kind, founders in initial.items():
        current = actors(bench, 'type='+kind)
        require(kind in court, ('no contact', kind, current))
        group = family(founders, current)
        fed = {p['lineage']: p for p in court[kind]}
        source = 'item' if kind == 'ocelot' else 'block'
        for p in group['parents']:
            meal = fed[p['lineage']]
            require(meal['last_meal'] == source and int(meal['consumed']) == int(meal['nutrition']) >= 6000
                    and meal['ready_at'] == meal['damage'] == '0' and int(p['age_ticks']) > 0
                    and int(p['consumed']) == int(p['nutrition']) + 6000
                    and start < int(p['ready_at']) - COOLDOWN <= bench.game_time(), (meal, p))
        result[kind] = dict(initial=founders, court=court[kind], **group)

    total, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    used = sum(int(m['consumed']) for g in result.values() for m in (*g['parents'], g['child']))
    require(int(total['births']) == len(PENS) and int(total['living']) == 3*len(PENS)
            and total['native_births'] == total['deaths'] == total['reborn'] == '0'
            and int(total['food_used']) == used, total)
    births = region_events(founders_by_region, region_counts(bench, PENS),
                           {k: dict(birth=1) for k in PENS}, {k: 3 for k in PENS})
    return dict(families=result, totals=total, regions=dict(founders=arrivals, births=births))
