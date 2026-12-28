"""Frozen 26.4 transition checks for an empty, hard-difficulty FULL Matrix world."""
from collections import Counter

if __package__:
    from .ecology_population import fields, require
else:
    from ecology_population import fields, require


RESERVE = 7333  # indivisible by any vanilla split count
COOLDOWN = 987654
PREY_USED = 6000
IDENTITY = ('lineage', 'life', 'traits', 'parent_a', 'parent_b', 'injuries', 'heat', 'falls', 'attacks')
RECORD = (*IDENTITY, 'species', 'nutrition', 'ready_at', 'hunger', 'fatigue')
KINDS = ('villager', 'zombie_villager', 'zombie', 'husk', 'frostbite', 'tadpole', 'frog', 'slime')
ENTRIES = 'birth natural spawn conversion_in split dimension_in migration_in reload hive_out bucket_out'.split()
EXITS = 'death conversion_out dimension_out migration_out disappear removed unload hive_in bucket_in'.split()


def region_counts(bench, kinds):
    # Pens can straddle either axis. Query all four 64-block cells in the
    # frozen tick, including the ones that are empty after a crossing.
    totals = {}
    for kind in kinds:
        cells = {(x, z) for x in (-1, 0) for z in (-1, 0)}
        lines = bench.query(*(f'execute positioned {x} 190 {z} run jepa ecology region {kind}'
                              for x, z in sorted(cells)))
        total = Counter()
        for row in (fields(line) for line in lines if line.startswith('region=')):
            cell = int(row['rx']), int(row['rz'])
            require(row['region'] == kind and row['dimension'] == 'minecraft:overworld'
                    and cell in cells and row['overflow'] == row['residual'] == '0', row)
            cells.remove(cell)
            events = {k: int(row[k]) for k in (*ENTRIES, *EXITS, 'reborn', 'live')}
            require(min(events.values()) >= 0 and events['live'] ==
                    sum(events[k] for k in ENTRIES)-sum(events[k] for k in EXITS), row)
            total.update(events)
        require(not cells, (kind, 'missing regions', cells))
        totals[kind] = total
    return totals


def region_events(before, after, expected, live):
    """Compare only this phase. World setup can already have recorded deaths."""
    evidence = {}
    for kind, current in after.items():
        delta = current.copy()
        delta.subtract(before[kind])
        crossings = delta.pop('migration_in')
        require(crossings == delta.pop('migration_out') >= 0, (kind, before[kind], current))
        del delta['live']
        changes = {k: v for k, v in delta.items() if v}
        require(changes == expected.get(kind, {}) and current['live'] == live.get(kind, 0),
                (kind, changes, expected, current, live))
        evidence[kind] = dict(live=current['live'], crossings=crossings, **changes)
    return evidence


def snapshot(bench):
    rows = bench.query('jepa inspect', 'jepa rebirth', 'jepa ecology')
    mobs = [fields(row) for row in rows if row.startswith('id=')]
    entries = {m['lineage']: {k: m[k] for k in RECORD} for m in mobs}
    status, = [fields(r) for r in rows if r.startswith('mode=FULL ')]
    ecology, = [fields(r) for r in rows if r.startswith('ecology=on ')]
    require(len(entries) == len(mobs) == int(ecology['living']), ('duplicate lineage', rows))
    return dict(entities=entries, chance=status['chance'],
                **{k: int(status[k]) for k in ('pending', 'deaths', 'queued', 'reborn')},
                **{k: int(ecology[k]) for k in ('births', 'native_births')})


def counter_check(start, current, deaths, queued, reborn):
    for key, delta in dict(deaths=deaths, queued=queued, reborn=reborn, pending=queued-reborn,
                           births=0, native_births=0).items():
        require(current[key] == start[key] + delta, (key, start, current))


def spawn(kind, x, extra=''):
    # Seed reserves independently of foraging to test the transfer in isolation.
    return (f'summon {kind} {x+.5} 190 0.5 {{PersistenceRequired:1b,Tags:["subject"],{extra}'
            '"fabric:attachments":{"mc_jepa_nano:prey_v1":6000,"mc_jepa_nano:nutrition_v1":'
            f'{{reserve:{RESERVE},readyAt:{COOLDOWN}L}}}}}}')


def one(state, kind):
    found = [e for e in state['entities'].values() if e['species'] == kind]
    require(len(found) == 1, (kind, state))
    return found[0]


def check_prey(bench, state):
    children = [e for e in state['entities'].values() if e['species'] == 'slime' and e['parent_a'] != 'none']
    child_used = 12000-(12000-PREY_USED)//len(children) if children else PREY_USED
    expected = {key: child_used if e in children else PREY_USED for key, e in state['entities'].items()}
    for used in set(expected.values()):
        rows = bench.query('execute as @e[type=!player] if data entity @s '
                           '{"fabric:attachments":{"mc_jepa_nano:prey_v1":' + str(used) + '}} run jepa inspect')
        matched = {fields(row)['lineage'] for row in rows if row.startswith('id=')}
        require(matched == {k for k, v in expected.items() if v == used}, ('prey allowance', used, matched, expected))
    state['prey_used'] = expected


def changed(previous, state, kind):
    current = state['entities'][previous['lineage']]
    require(current['species'] == kind and all(current[k] == previous[k] for k in IDENTITY)
            and int(current['nutrition']) == RESERVE and int(current['ready_at']) == COOLDOWN
            and abs(float(current['hunger'])-31) < 1 and abs(float(current['fatigue'])-21) < 1,
            (previous, current))


def run(bench):
    start = snapshot(bench)
    require(start['chance'] == '0%' and start['pending'] == 0 and not start['entities'], start)
    previous = region_counts(bench, KINDS)

    def check_regions(state, expected):
        nonlocal previous
        # The NoAI attacker remains a living zombie outside the managed set.
        live = Counter(e['species'] for e in state['entities'].values())
        live['zombie'] += 1
        current = region_counts(bench, KINDS)
        state['regions'] = region_events(previous, current, expected, live)
        previous = current

    try:
        # Build separate pens. Give the victim a second life before infection to
        # catch false rebirth counts on either side of a conversion.
        bench.query('jepa rebirth chance 100',
                    *(f'fill {x-2} 189 -2 {x+2} 194 2 stone hollow' for x in range(-36, 37, 12)),
                    *(f'fill {x-1} 190 -1 {x+1} 192 1 water' for x in (-12, 0, 12)),
                    'summon villager -35.5 190 0.5 {Tags:["first"]}', 'kill @e[tag=first]',
                    spawn('villager', -24), spawn('husk', -12, 'DrownedConversionTime:1,'),
                    spawn('frostbite', 0, 'DrownedConversionTime:1,'), spawn('tadpole', 12, 'Age:23998,'),
                    spawn('slime', 24, 'Size:1,'), 'execute as @e[tag=subject] run jepa needs 31 21',
                    'summon zombie -23.5 190 1.5 {NoAI:1b,Tags:["attacker"]}')
        original = snapshot(bench)
        counter_check(start, original, 1, 1, 1)
        victim = one(original, 'villager')
        parent = one(original, 'slime')
        require(victim['life'] == '2' and original['chance'] == '100%' and all(
            int(e['nutrition']) == RESERVE and int(e['ready_at']) == COOLDOWN
            for e in original['entities'].values()), original)
        check_regions(original, dict(villager=dict(spawn=2, death=1, reborn=1),
                                     **{k: dict(spawn=1) for k in ('husk', 'frostbite', 'tadpole', 'slime', 'zombie')}))

        # A waiting donor of each destination species must survive every change.
        donors = ('zombie_villager', 'villager', 'zombie', 'frog', 'slime')
        bench.query(*(f'summon {kind} 36.5 190 0.5 {{Tags:["donor"],Size:0}}' for kind in donors),
                    'kill @e[tag=donor]',
                    'damage @e[type=villager,tag=subject,limit=1] 100 minecraft:mob_attack by @e[tag=attacker,limit=1]')
        infected = snapshot(bench)
        changed(victim, infected, 'zombie_villager')
        counter_check(start, infected, 6, 6, 1)
        check_prey(bench, infected)
        infection = {kind: dict(spawn=1, death=1) for kind in donors}
        infection['villager']['conversion_out'] = 1
        infection['zombie_villager']['conversion_in'] = 1
        check_regions(infected, infection)

        bench.query('data merge entity @e[type=zombie_villager,tag=!donor,limit=1] {ConversionTime:2}',
                    'kill @e[type=slime,tag=subject]')
        bench.sprint(5)
        converted = snapshot(bench)
        counter_check(start, converted, 7, 6, 1)
        changed(victim, converted, 'villager')
        changed(one(original, 'tadpole'), converted, 'frog')
        for kind in ('husk', 'frostbite'):
            changed(one(original, kind), converted, 'zombie')

        bench.sprint(21)
        split = snapshot(bench)
        counter_check(start, split, 7, 6, 1)
        children = [e for e in split['entities'].values() if e['species'] == 'slime']
        require(parent['lineage'] not in split['entities'] and 2 <= len(children) <= 4
                and all(c['life'] == '1' and c['parent_a'] == parent['lineage']
                        and c['parent_b'] == 'none' and int(c['ready_at']) == COOLDOWN for c in children)
                and sum(int(c['nutrition']) for c in children) == RESERVE, split)
        check_prey(bench, split)
        # The split parent's death and the later appearance of its children
        # form one operation. No child should receive an ordinary birth credit.
        check_regions(split, dict(zombie_villager=dict(conversion_out=1), villager=dict(conversion_in=1),
                                  tadpole=dict(conversion_out=1), frog=dict(conversion_in=1),
                                  husk=dict(conversion_out=1), frostbite=dict(conversion_out=1),
                                  zombie=dict(conversion_in=2), slime=dict(death=1, split=len(children))))
        # Only ordinary spawns may now consume the saved queue.
        bench.query(*(f'summon {kind} 36.5 190 0.5 {{Tags:["returning"],Size:0}}' for kind in donors))
        restored = snapshot(bench)
        counter_check(start, restored, 7, 6, 6)
        require(all(e['life'] == '2' for key, e in restored['entities'].items()
                    if key not in split['entities']), restored)
        check_regions(restored, {kind: dict(spawn=1, reborn=1) for kind in donors})
        return dict(start=start, original=original, infected=infected, converted=converted,
                    split=split, restored=restored)
    finally:
        bench.query('jepa rebirth chance 0', 'kill @e[tag=returning]', 'kill @e[tag=attacker]')


def verify_restart(bench, report):
    current = snapshot(bench)
    require(current['pending'] == 0 and current['chance'] == '0%', current)
    check_prey(bench, current)
    for key, saved in report['split']['entities'].items():
        live = current['entities'][key]
        require(all(saved[k] == live[k] for k in (*IDENTITY, 'species', 'nutrition', 'ready_at')),
                ('restart', saved, live))
    return current
