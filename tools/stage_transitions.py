"""Frozen 26.4 transition checks for an empty, hard-difficulty FULL Matrix world."""
if __package__:
    from .ecology_population import fields, require
else:
    from ecology_population import fields, require


RESERVE = 7333  # indivisible by any vanilla split count
COOLDOWN = 987654
PREY_USED = 6000
IDENTITY = ('lineage', 'life', 'traits', 'parent_a', 'parent_b', 'injuries', 'heat', 'falls', 'attacks')
RECORD = (*IDENTITY, 'species', 'nutrition', 'ready_at', 'hunger', 'fatigue')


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

        # A waiting donor of each destination species must survive every change.
        donors = ('zombie_villager', 'villager', 'zombie', 'frog', 'slime')
        bench.query(*(f'summon {kind} 36.5 190 0.5 {{Tags:["donor"],Size:0}}' for kind in donors),
                    'kill @e[tag=donor]',
                    'damage @e[type=villager,tag=subject,limit=1] 100 minecraft:mob_attack by @e[tag=attacker,limit=1]')
        infected = snapshot(bench)
        changed(victim, infected, 'zombie_villager')
        counter_check(start, infected, 6, 6, 1)
        check_prey(bench, infected)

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
        # Only ordinary spawns may now consume the saved queue.
        bench.query(*(f'summon {kind} 36.5 190 0.5 {{Tags:["returning"],Size:0}}' for kind in donors))
        restored = snapshot(bench)
        counter_check(start, restored, 7, 6, 6)
        require(all(e['life'] == '2' for key, e in restored['entities'].items()
                    if key not in split['entities']), restored)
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
