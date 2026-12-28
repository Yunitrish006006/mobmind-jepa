"""Follow two pasture families through autonomous births, growth and a restart."""
from ecology_population import CAPACITY, COOLDOWN, MATURITY, fields, require
from ecology_species import family
from stage_grass import pen, spawn

PENS = {'cow': -24, 'sheep': 24}
PARENTS = ('parent_a', 'parent_b')
GRANDPARENTS = ('grand_a1', 'grand_a2', 'grand_b1', 'grand_b2')
IDENTITY = ('species', 'lineage', 'life', 'traits', *PARENTS, *GRANDPARENTS)
RECORD = (*IDENTITY, 'age_ticks', 'ready_at', 'nutrition', 'consumed', 'hunger',
          'fatigue', 'decisions', 'courting', 'goal')


def pasture(kind):
    return f'@e[type={kind},x={PENS[kind]-1},y=190,z=-1,dx=2,dy=3,dz=2]'


def inspect(bench, selector):
    rows = bench.query(f'execute as {selector} run jepa inspect')
    return [{key: mob[key] for key in RECORD} for mob in map(fields, rows) if 'id' in mob]


def census(bench, births):
    total, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    mobs = inspect(bench, '@e[type=!player]')
    saved = {m['lineage']: {key: m[key] for key in IDENTITY} for m in mobs}
    require(len(saved) == len(mobs) == int(total['living']) == 5*len(PENS)
            and int(total['births']) == births and total['native_births'] == total['deaths'] == total['reborn'] == '0'
            and sum(int(m['consumed']) for m in mobs) == int(total['food_used']), (total, mobs))
    return saved


def breed(bench, generation):
    before = {}
    for kind, x in PENS.items():
        if generation == 1:
            bench.query(spawn(kind, x-1, 'first'), spawn(kind, x+1, 'second'))
        else:
            # The grown child has the entire pasture. Introduce a fresh unrelated adult.
            bench.query(f'tp {pasture(kind)} {x-.5} 190 0.5', spawn(kind, x+1, 'outsider'))
        bench.query(f'execute as {pasture(kind)} run jepa needs 90 0')
        pair = inspect(bench, pasture(kind))
        founders = [p for p in pair if p['parent_a'] == 'none']
        require(len(pair) == 2 and len(founders) == 3-generation
                and all(p['age_ticks'] == '0' and float(p['hunger']) == 90 and float(p['fatigue']) == 0 for p in pair)
                and all(p['nutrition'] == p['consumed'] == '0'
                        and all(p[k] == 'none' for k in (*PARENTS, *GRANDPARENTS)) for p in founders), pair)
        before[kind] = pair

    start = bench.game_time()
    bench.sprint(500)
    now = bench.game_time()
    result = {}
    for kind, x in PENS.items():
        group = family(before[kind], inspect(bench, pasture(kind)))
        young = group['child']
        parents = {p['lineage']: p for p in before[kind]}
        expected = [parents[young[k]][ancestor] for k in PARENTS for ancestor in PARENTS]
        require([young[k] for k in GRANDPARENTS] == expected, (young, expected))
        for p in group['parents']:
            old = parents[p['lineage']]
            eaten = int(p['consumed']) - int(old['consumed'])
            # The growing animal may already have filled its reserve before this meal.
            credit = min(CAPACITY, int(old['nutrition']) + eaten)
            born = int(p['ready_at']) - COOLDOWN
            require(eaten > 0 and credit - int(p['nutrition']) == CAPACITY//2
                    and start < born <= now and int(p['age_ticks']) > 0
                    and abs(int(young['age_ticks']) + MATURITY - (now-born)) <= 1, (old, p, young))
        result[kind] = dict(before=before[kind], **group)
        # Move each parent into a separate, provisioned pen. Leave the newborn in place.
        offset = 10*generation
        for p, dest in zip(group['parents'], (x-offset, x+offset)):
            bench.query(f'tp {p["lineage"]} {dest+.5} 190 0.5')
    return result


def grow(bench, families):
    start = bench.game_time()
    babies = {}
    for kind in PENS:
        baby, = inspect(bench, pasture(kind))
        require(baby['lineage'] == families[kind]['child']['lineage']
                and -MATURITY <= int(baby['age_ticks']) < -23000, baby)
        babies[kind] = baby
    # Sample just before maturity as well as after it to catch accelerated growth.
    for target in (23000, MATURITY):
        bench.sprint(start + target - bench.game_time())
        elapsed = bench.game_time() - start
        for kind, baby in babies.items():
            current, = inspect(bench, pasture(kind))
            require(all(current[k] == baby[k] for k in IDENTITY)
                    and int(current['age_ticks']) == min(0, int(baby['age_ticks']) + elapsed)
                    and int(current['consumed']) > int(baby['consumed']), (elapsed, baby, current))
            families[kind]['juvenile' if target < MATURITY else 'adult'] = dict(elapsed=elapsed, **current)


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false')
    for center in PENS.values():
        for x in range(center-20, center+21, 10):
            bench.query(pen(x), f'fill {x-1} 189 -1 {x+1} 189 1 grass_block')
    children = breed(bench, 1)
    grow(bench, children)
    grandchildren = breed(bench, 2)
    for kind in PENS:
        require(children[kind]['adult']['lineage'] in {p['lineage'] for p in grandchildren[kind]['parents']},
                grandchildren[kind])
    return dict(children=children, grandchildren=grandchildren, saved=census(bench, 2*len(PENS)))


def verify_restart(bench, original):
    loaded = census(bench, 0)
    require(loaded == original['saved'], (loaded, original['saved']))
    families = {kind: {'child': group['child']} for kind, group in original['grandchildren'].items()}
    grow(bench, families)
    for kind, x in PENS.items():
        elder = original['children'][kind]['parents'][0]['lineage']
        require(elder in {families[kind]['adult'][k] for k in GRANDPARENTS}, families[kind])
        bench.query(f'tp {pasture(kind)} {x-.5} 190 0.5', f'tp {elder} {x+1.5} 190 0.5',
                    f'execute as {pasture(kind)} run jepa needs 0 0')
        pair = inspect(bench, pasture(kind))
        require({p['lineage'] for p in pair} == {elder, families[kind]['adult']['lineage']}
                and all(p['age_ticks'] == '0' and int(p['ready_at']) <= bench.game_time()
                        and int(p['nutrition']) >= CAPACITY//2 for p in pair), pair)
        families[kind]['kin'] = pair

    for ticks in (45, 455):
        bench.sprint(ticks)
        for kind, group in families.items():
            pair = inspect(bench, pasture(kind))
            old = {p['lineage']: p for p in group['kin']}
            require(len(pair) == 2 and all(p['courting'] == p['age_ticks'] == '0' and p['goal'] != 'court'
                    and p['ready_at'] == old[p['lineage']]['ready_at']
                    and int(p['decisions']) > int(old[p['lineage']]['decisions']) for p in pair), pair)
            group['early' if ticks == 45 else 'late'] = pair
    require(census(bench, 0) == loaded, loaded)
    return dict(loaded=loaded, grandparent_control=families)
