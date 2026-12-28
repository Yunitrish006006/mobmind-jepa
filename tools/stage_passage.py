"""Cross two linked Nether portals, unload the destination chunk, then restart."""
import json
from uuid import UUID

if __package__:
    from .ecology_population import fields, require
    from .region_check import delta, regions
else:
    from ecology_population import fields, require
    from region_check import delta, regions


HOME = 'minecraft:overworld'
NETHER = 'minecraft:the_nether'
# Keep both rooms inside one chunk apiece, below the Nether ceiling. The
# overworld room is inside the matrix's existing force-loaded strip.
PORTALS = {HOME: (36, 12), NETHER: (4, 4)}
BEFORE = {'cow': HOME, 'hoglin': NETHER}
AFTER = {'cow': NETHER, 'hoglin': HOME}
IDS = {'cow': 101, 'hoglin': 201}
KIN = ('parent_a', 'parent_b', 'grand_a1', 'grand_a2', 'grand_b1', 'grand_b2')
RECORD = ('species', 'lineage', 'life', 'traits', *KIN, 'injuries', 'heat',
          'falls', 'attacks', 'nutrition', 'ready_at')


def room(dimension):
    x, z = PORTALS[dimension]
    for command in (
        f'fill {x-3} 95 {z-3} {x+4} 100 {z+3} stone hollow',
        f'fill {x-1} 95 {z} {x+2} 99 {z} obsidian',
        f'fill {x} 96 {z} {x+1} 98 {z} air',
        f'setblock {x} 96 {z} fire',
    ):
        yield f'execute in {dimension} run {command}'


def spawn(kind):
    dimension = BEFORE[kind]
    x, z = PORTALS[dimension]
    uid = IDS[kind]
    # Isolate identity from suffocation and incidental portal-exit damage.
    # A body UUID alone would mask a lost mind if the loader created a founder.
    parents = {key: str(UUID(int=uid+i)) for i, key in enumerate(('a', 'b', 'aa', 'ab', 'ba', 'bb'), 2)}
    mind = dict(species=kind, lineage=str(UUID(int=uid+1)), life=3, temperament=uid,
                injuries=2, falls=1, heat=1, dimension=dimension, parents=parents)
    data = json.dumps(mind, separators=(',', ':'))
    immune = 'IsImmuneToZombification:1b,' if kind == 'hoglin' else ''
    return (f'execute in {dimension} run summon {kind} {x+1} 96 {z+.5} '
            f'{{UUID:[I;0,0,0,{uid}],PersistenceRequired:1b,Invulnerable:1b,Tags:["passage"],{immune}'
            f'''"fabric:attachments":{{"mc_jepa_nano:mind_v1":'{data}','''
            f'"mc_jepa_nano:nutrition_v1":{{reserve:{7000+uid},readyAt:987654L}}}}}}')


def wait_chunk(bench, loading):
    condition = 'if' if loading else 'unless'
    for _ in range(60):
        bench.sprint(20)
        rows = bench.query(f'execute in {NETHER} {condition} loaded 4 96 4 run jepa ecology')
        if rows and (loading or fields(rows[0])['living'] == '1'):
            return
    raise RuntimeError(f'Nether chunk did not {"load" if loading else "unload"}')


def ledgers(bench):
    return {dim: regions(bench, IDS, [(x//64, z//64)], dim) for dim, (x, z) in PORTALS.items()}


def census(bench, locations):
    rows = bench.query('jepa ecology', 'jepa rebirth')
    counts, = [fields(r) for r in rows if r.startswith('ecology=on ')]
    status, = [fields(r) for r in rows if r.startswith('mode=FULL ')]
    require(int(counts['living']) == len(locations) and status['chance'] == '100%'
            and all(status[k] == '0' for k in ('deaths', 'queued', 'pending', 'reborn'))
            and counts['births'] == counts['native_births'] == '0', rows)
    # Count tagged bodies separately from managed actors to catch an orphaned copy.
    bodies = bench.query('execute as @e[tag=passage] run jepa ecology')
    require(len(bodies) == len(locations), (locations, bodies))
    entities = {}
    for kind, dimension in locations.items():
        uid = IDS[kind]
        body = str(UUID(int=uid))
        x, z = PORTALS[dimension]
        rows = bench.query(f'execute as {body} at @s if dimension {dimension} positioned {x+1} 96 {z+.5} '
                           f'if entity @s[tag=passage,type={kind},distance=..5] run jepa inspect')
        mobs = [fields(r) for r in rows if r.startswith('id=')]
        require(len(mobs) == 1, (kind, dimension, rows))
        mob, = mobs
        require(mob['lineage'] == str(UUID(int=uid+1)) and mob['life'] == '3'
                and [mob[k] for k in KIN] == [str(UUID(int=uid+i)) for i in range(2, 8)]
                and int(mob['nutrition']) == 7000+uid and mob['ready_at'] == '987654', mob)
        entities[kind] = dict(uuid=body, dimension=dimension, **{k: mob[k] for k in RECORD})
    regional = ledgers(bench)
    for dim, rows in regional.items():
        for kind, row in rows.items():
            require(row['live'] == int(locations.get(kind) == dim), (dim, kind, locations, row))
    return dict(entities=entities, ecology=counts, rebirth=status, regions=regional)


def run(bench):
    # Ignore any generated Nether mobs before establishing the FULL baseline.
    bench.query('jepa mode test', f'execute in {NETHER} run forceload add 4 4')
    wait_chunk(bench, True)
    bench.query('kill @e[type=!player]', *room(HOME), *room(NETHER))
    bench.sprint(25)
    for dimension, (x, z) in PORTALS.items():
        require(bench.query(f'execute in {dimension} if block {x} 96 {z} nether_portal '
                            f'if block {x+1} 98 {z} nether_portal run jepa ecology'), dimension)
    baseline = ledgers(bench)
    bench.query('jepa mode full', 'jepa rebirth chance 100', spawn('cow'), spawn('hoglin'))
    original = census(bench, BEFORE)
    bench.sprint(8)
    crossed = census(bench, AFTER)
    expected = {kind: dict(mob, dimension=AFTER[kind]) for kind, mob in original['entities'].items()}
    require(crossed['entities'] == expected, (original, crossed))
    for kind, src in BEFORE.items():
        dst = AFTER[kind]
        for dim in PORTALS:
            delta(baseline[dim][kind], original['regions'][dim][kind],
                  **(dict(live=1, spawn=1) if dim == src else {}))
        delta(original['regions'][src][kind], crossed['regions'][src][kind], live=-1, dimension_out=1)
        delta(original['regions'][dst][kind], crossed['regions'][dst][kind], live=1, dimension_in=1)

    # Extinguish both portals before cooldown expires. Allow the vanilla portal
    # ticket to expire and observe actual absence before requesting this chunk again.
    bench.query(*(f'execute in {dim} run setblock {x} 96 {z} air' for dim, (x, z) in PORTALS.items()),
                f'execute in {NETHER} run forceload remove 4 4')
    wait_chunk(bench, False)
    unloaded = census(bench, {'hoglin': HOME})
    bench.query(f'execute in {NETHER} run forceload add 4 4')
    wait_chunk(bench, True)
    bench.sprint(25)
    restored = census(bench, AFTER)
    require(restored['entities'] == expected, (crossed, restored))
    for dim in PORTALS:
        for kind in IDS:
            cow = dim == NETHER and kind == 'cow'
            delta(crossed['regions'][dim][kind], unloaded['regions'][dim][kind],
                  **(dict(live=-1, unload=1) if cow else {}))
            delta(unloaded['regions'][dim][kind], restored['regions'][dim][kind],
                  **(dict(live=1, reload=1) if cow else {}))
    return dict(baseline=baseline, original=original, crossed=crossed, unloaded=unloaded, restored=restored)


def verify_restart(bench, original):
    wait_chunk(bench, True)
    bench.sprint(25)
    current = census(bench, AFTER)
    require(current['entities'] == original['restored']['entities'], (original['restored'], current))
    for kind, dim in AFTER.items():
        delta({}, current['regions'][dim][kind], live=1, reload=1)
    return current
