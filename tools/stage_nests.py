"""Run in an isolated, frozen FULL world, with a save and restart between calls."""

if __package__:
    from .ecology_population import fields, require
else:
    from ecology_population import fields, require


def actors(bench, selector):
    rows = bench.query(f'execute as @e[{selector}] run jepa inspect')
    keys = ('lineage', 'parent_a', 'parent_b', 'life', 'age_ticks', 'consumed', 'nutrition',
            'ready_at', 'hunger', 'goal', 'controller', 'pregnant')
    return [{k: v for k, v in fields(r).items() if k in keys} for r in rows if r.startswith('id=')]


def totals(bench):
    row, = [fields(r) for r in bench.query('jepa ecology') if r.startswith('ecology=on ')]
    return {key: int(row[key]) for key in ('births', 'native_births', 'reborn')}


def has(bench, condition):
    return any(r.startswith('ecology=on ') for r in bench.query(f'execute {condition} run jepa ecology'))


def eggs(bench, x):
    return next((n for n in range(1, 5) if has(bench, f'if block {x} 190 0 turtle_egg[eggs={n}]')), 0)


def spawn(kind, x, tag, extra=''):
    return (f'summon {kind} {x+.5} 190 0.5 '
            f'{{{extra}Age:0,OnGround:1b,PersistenceRequired:1b,Tags:["{tag}"]}}')


def before(bench):
    # Feeding lanes separate the hunters so each has access to exactly three small slimes.
    bench.query('fill -34 188 -2 -30 193 2 stone')
    for x in (-33, -31):
        bench.query(f'fill {x} 190 0 {x} 192 0 air', spawn('frog', x, 'hunters'),
                    *[spawn('slime', x, 'prey', 'Size:0,NoAI:1b,') for _ in range(3)])
    bench.query('execute as @e[tag=hunters] run jepa needs 90 0',
                'fill -2 189 -2 2 193 2 stone hollow', 'fill -1 190 -1 1 190 1 water',
                'fill -1 190 -1 1 190 1 seagrass',
                *[spawn('turtle', x, 'grazers', 'home_pos:[I;0,190,0],') for x in (-.7, .7)],
                'execute as @e[tag=grazers] run jepa needs 90 0')
    for _ in range(15):
        bench.sprint(80)
        fed = {tag: actors(bench, f'tag={tag}') for tag in ('hunters', 'grazers')}
        if all(len(pair) == 2 and all(int(a['consumed']) >= 6000 for a in pair) for pair in fed.values()):
            break
    else:
        raise ValueError(('insufficient food', fed))
    bench.query('fill -32 190 0 -32 192 0 air', 'fill -1 190 -1 1 190 1 air')
    for _ in range(12):
        bench.sprint(100)
        paid = {tag: actors(bench, f'tag={tag}') for tag in fed}
        if all(len(pair) == 2 and all(int(a['ready_at']) > 0 for a in pair) for pair in paid.values()):
            break
    else:
        raise ValueError(('pair did not conceive', paid))
    for pair in paid.values():
        require(all(int(a['consumed']) - int(a['nutrition']) == 6000 for a in pair), pair)
        require(sum(a['pregnant'] == 'true' for a in pair) == 1, pair)
    require(not any(totals(bench).values()), ('dry pens', paid))

    # Supply a shoreline and just one eligible home beach block. Two vanilla
    # controls are player-fed equivalents, one of which will lose its clutch.
    bench.query('fill -33 190 -1 -31 192 -1 air', 'fill -33 189 -1 -31 189 -1 water',
                'setblock 0 188 0 stone', 'setblock 0 189 0 sand')
    for x, tag in ((16, 'vanilla'), (32, 'broken')):
        bench.query(f'fill {x-2} 189 -2 {x+2} 193 2 stone hollow', f'setblock {x} 188 0 stone', f'setblock {x} 189 0 sand',
                    *[spawn('turtle', x+dx, tag, f'home_pos:[I;{x},190,0],InLove:550,') for dx in (-.7, .7)])
    for _ in range(12):
        bench.sprint(150)
        if (all(has(bench, f'if block {x} 190 0 turtle_egg') for x in (0, 16, 32))
                and any(has(bench, f'if block {x} 190 -1 frogspawn') for x in (-33, -32, -31))):
            break
    else:
        raise ValueError(('missing clutch', actors(bench, 'type=turtle'), actors(bench, 'type=frog')))
    counts = {tag: eggs(bench, x) for x, tag in ((0, 'grazers'), (16, 'vanilla'), (32, 'broken'))}
    parents = {tag: actors(bench, f'tag={tag}') for tag in ('hunters', *counts)}
    require(all(counts.values()) and all(len(pair) == 2 for pair in parents.values()), (counts, parents))
    bench.query('setblock 32 190 0 air', 'setblock 32 190 0 turtle_egg')
    require(not any(totals(bench).values()) and not actors(bench, 'type=tadpole'), parents)
    return dict(parents=parents, eggs=counts, paid=paid)


def after(bench, state):
    counts = state['eggs']
    parents = {tag: {p['lineage'] for p in pair} for tag, pair in state['parents'].items()}
    for tag, founders in parents.items():
        require({a['lineage'] for a in actors(bench, f'tag={tag}')} == founders, tag)
    require(eggs(bench, 0) == counts['grazers'] and eggs(bench, 16) == counts['vanilla']
            and eggs(bench, 32) == 1 and not any(totals(bench).values()), counts)
    # 26.4's day timeline sets hatch chance to one from 21062 to 21905.
    bench.query('time set 21200', 'gamerule minecraft:random_tick_speed 512')
    try:
        bench.sprint(240)
    finally:
        bench.query('gamerule minecraft:random_tick_speed 0')
    babies = [a for a in actors(bench, 'type=turtle') if int(a['age_ticks']) < 0]
    require(len(babies) == counts['grazers'] + counts['vanilla'] + 1, babies)
    for tag in ('grazers', 'vanilla'):
        require(sum({a['parent_a'], a['parent_b']} == parents[tag] for a in babies) == counts[tag], babies)
    require(sum(a['parent_a'] == a['parent_b'] == 'none' for a in babies) == 1, babies)
    turtle_totals = totals(bench)
    require(turtle_totals == dict(births=counts['grazers'], native_births=counts['vanilla'], reborn=0),
            turtle_totals)

    # The vanilla scheduled frogspawn tick survives the restart (3600..11999).
    for _ in range(6):
        bench.sprint(2000)
        tadpoles = actors(bench, 'type=tadpole')
        if tadpoles:
            break
    require(2 <= len(tadpoles) <= 5 and all({a['parent_a'], a['parent_b']} == parents['hunters']
                                          for a in tadpoles), tadpoles)
    children = babies + tadpoles
    ids = {a['lineage'] for a in children}
    require(len(ids) == len(children) and ids.isdisjoint(set.union(*parents.values()))
            and all(a['life'] == '1' for a in children), children)
    bench.sprint(50)
    final = totals(bench)
    require(final == dict(births=counts['grazers'] + len(tadpoles), native_births=counts['vanilla'], reborn=0),
            final)
    return dict(turtles=babies, tadpoles=tadpoles, totals=final)
