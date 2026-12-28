"""Observe shortage-driven travel, cross-region accounting and paid meals."""
from ecology_population import fields, require
from stage_flight import condition


# Species, spawn block z, first interior z, bed, food. Keep the complete
# turtle lane in rz=0 so sideways swimming cannot register as a migration.
LANES = (
    ('pig', -10, -11, 'farmland[moisture=7]', 'carrots[age=7]'),
    ('turtle', 0, 0, 'sand', 'seagrass'),
    ('bee', 10, 9, 'dirt', 'dandelion'),
)


def lane(kind, z, lo, bed, food):
    hi = lo+2
    yield f'fill -11 189 {lo-1} 12 193 {hi+1} stone hollow'
    yield f'fill -10 193 {lo} 11 193 {hi} sea_lantern'
    if kind == 'turtle':
        yield f'fill -10 190 {lo} 11 192 {hi} water'
    yield f'fill -7 190 {lo} -7 192 {hi} stone'
    if bed=="sand":
        yield f"fill 5 188 {lo} 5 188 {hi} stone"
    yield f'fill 5 189 {lo} 5 189 {hi} {bed}'
    yield f'fill 5 190 {lo} 5 190 {hi} {food}'
    # An adult turtle is wider than one block. Leave room for its hitbox.
    center = .9 if kind == 'turtle' else z+.5
    extra = 'home_pos:[I;-9,190,0],' if kind == 'turtle' else ''
    yield (f'summon {kind} -8.5 190 {center} '
           f'{{UUID:[I;108,8,1,{z+11}],Tags:["journey","{kind}"],Age:0,'
           f'{extra}PersistenceRequired:1b,Rotation:[-90f,0f]}}')


def inspect(bench, kind):
    row, = [fields(line) for line in bench.query(f'execute as @e[tag={kind}] run jepa inspect')
            if line.startswith('id=')]
    require(row['species'] == kind and int(row['age_ticks']) >= 0 and row['damage'] == '0', row)
    keys = 'id lineage goal controller consumed last_meal migration_starts migration_success migration_steps'
    return {key: row[key] for key in keys.split()}


def regions(bench, kind, z):
    result = []
    for x in (-9, 5):
        lines = bench.query(f'execute positioned {x} 190 {z} run jepa ecology region {kind}')
        row, = [fields(line) for line in lines if line.startswith(f'region={kind} ')]
        require(row['dimension'] == 'minecraft:overworld' and row['overflow'] == row['residual'] == '0'
                and (int(row['rx']), int(row['rz'])) == (x//64, z//64), row)
        result.append({key: int(row[key]) for key in
                       ('rx', 'rz', 'live', 'migration_in', 'migration_out', 'residual')})
    return result


def debit(bench,kind,z):
    row,=[fields(s) for s in bench.query(f'execute positioned 5 190 {z} run jepa ecology stock {kind} 2')
          if s.startswith('stock=')]
    require(row['patches']=='3',row)
    return int(row['capacity'])-int(row['remaining'])


def run(bench):
    bench.query('time set noon', 'weather clear', 'gamerule minecraft:mob_griefing false',
                *(cmd for spec in LANES for cmd in lane(*spec)),
                'execute as @e[tag=journey] run jepa needs 90 0')
    start = bench.game_time()
    bench.sprint(90)
    opened = bench.game_time()-start
    require(90 <= opened < 120, opened)
    results = {}
    for kind, z, lo, _, food in LANES:
        # Food is already present, beyond local search and behind solid stone.
        require(condition(bench, f'if block -7 190 {z} stone if block 5 190 {z} {food} '
                          f'if entity @e[tag={kind},x=-10,y=190,z={lo},dx=2,dy=2,dz=2]'), kind)
        before = inspect(bench, kind)
        origin, target = regions(bench, kind, z)
        require(before['consumed'] == before['migration_starts'] == before['migration_success'] == '0'
                and (origin['live'], target['live']) == (1, 0), (kind, before, origin, target))
        require(debit(bench,kind,z)==0,kind)
        results[kind] = dict(gated=before, baseline=[origin, target])

    # Open every gate before the 120-tick threshold. Only observe from here on.
    bench.query(*(f'fill -7 190 {lo} -7 192 {lo+2} ' + ('water' if kind == 'turtle' else 'air')
                  for kind, _, lo, _, _ in LANES))
    for _ in range(60):
        bench.sprint(10)
        tick = bench.game_time()-start
        for kind, z, *_ in LANES:
            trial = results[kind]
            if 'fed_at' in trial:
                continue
            row = trial['latest'] = inspect(bench, kind)
            require(all(row[k] == trial['gated'][k] for k in ('id', 'lineage')), trial)
            if int(row['migration_starts']):
                trial.setdefault('started_by', tick)
            if not int(row['consumed']):
                continue
            require('started_by' in trial and trial['started_by'] >= 120
                    and row['last_meal'] == 'block' and float(row['migration_steps']) > 0, trial)
            if not int(row['migration_success']):
                continue
            require(condition(bench, f'positioned 5.5 190.5 {z+.5} if entity @e[tag={kind},distance=..4]'),
                    (kind, trial))
            origin, target = trial['after'] = regions(bench, kind, z)
            old, new = trial['baseline']
            require((origin['live'], target['live']) == (0, 1)
                    and origin['migration_out']-old['migration_out'] == target['migration_in']-new['migration_in'] > 0
                    and origin['migration_in']-old['migration_in'] == target['migration_out']-new['migration_out'],
                    (kind, trial))
            trial['debited']=debit(bench,kind,z)
            require(trial['debited']==int(row['consumed']),trial)
            trial['fed_at'] = tick
        if all('fed_at' in trial for trial in results.values()):
            # New, hungry subjects in the same three habitats. Keep the
            # gates sealed for longer than the migration threshold.
            for k,_,low,_,_ in LANES:
                bench.query(f'fill -7 190 {low} -7 192 {low+2} stone',
                            f'summon {k} -8.5 190 {low+1.5} {{Tags:["sealed"],Age:0,OnGround:1b,PersistenceRequired:1b}}')
            bench.query('execute as @e[tag=sealed] run jepa needs 90 0')
            bench.sprint(250)
            sealed=[fields(s) for s in bench.query('execute as @e[tag=sealed] run jepa inspect') if s.startswith('id=')]
            require(len(sealed)==3 and all(a['consumed']==a['damage']==a['migration_starts']=='0'
                                           and int(a['migration_probes'])>0 for a in sealed),sealed)
            return dict(gate_opened=opened, lanes=results,
                        sealed={a['species']:{key:a[key] for key in ('migration_probes','migration_starts','consumed','damage')}
                                for a in sealed})
    raise ValueError(('incomplete migration', results))
