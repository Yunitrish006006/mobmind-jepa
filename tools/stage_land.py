"""Land ecology in a frozen FULL Matrix world. Only the equine cross uses InLove."""
from ecology_population import fields, require
from ecology_species import family
from stage_grass import pen, spawn
from stage_nests import has, totals


def actors(bench, selector):
    keys = ('species lineage traits parent_a parent_b life age_ticks hunger consumed nutrition ready_at '
            'courting goal controller bites damage last_meal curled resting caravan tail trusting').split()
    return [{k: v for k, v in fields(row).items() if k in keys}
            for row in bench.query(f'execute as @e[{selector}] run jepa inspect') if row.startswith('id=')]


def one(bench, tag):
    actor, = actors(bench, 'tag='+tag)
    return actor


def hunger(tag):
    return f'execute as @e[tag={tag}] run jepa needs 90 0'


def meals(bench):
    for x, kind, block in ((-36, 'horse', 'hay_block'), (-24, 'donkey', 'grass_block'),
                           (-12, 'llama', 'hay_block'), (0, 'goat', 'grass_block'),
                           (12, 'mooshroom', 'mycelium')):
        bench.query(pen(x), f'setblock {x} 189 0 {block}', spawn(kind, x, 'fed'))
    # Match the pose age in both pens, beyond the 52-tick standing transition.
    pose_tick = bench.game_time() - 60
    for z, tag, pose in ((0, 'fed', pose_tick), (9, 'rest', -pose_tick)):
        bench.query(f'fill 21 189 {z-3} 27 194 {z+3} stone hollow', f'setblock 25 188 {z} stone',
                    f'setblock 25 189 {z} sand', f'setblock 25 190 {z} cactus',
                    spawn('camel', 23, tag, f'LastPoseTick:{pose}L,', z))
    bench.query(hunger('rest'), pen(36), spawn('ocelot', 36, 'fed', 'Trusting:1b,'),
                'summon item 36.5 190 0.5 {Item:{id:"minecraft:cod",count:2}}', hunger('fed'))
    bench.sprint(120)
    resting = one(bench, 'rest')
    require(resting['resting'] == 'true' and resting['controller'] == 'vanilla'
            and resting['consumed'] == resting['damage'] == '0', resting)
    group = {a['species']: a for a in actors(bench, 'tag=fed')}
    require(len(group) == 7 and all(int(a['consumed']) >= 6000 and a['consumed'] == a['nutrition']
                                    for a in group.values()), group)
    require(group['camel']['damage'] == '0' and group['ocelot']['trusting'] == 'true'
            and group['ocelot']['last_meal'] == 'item' and group['ocelot']['consumed'] == '6000', group)
    # A real dispenser shear must preserve the fed body through the conversion.
    before = totals(bench)
    bench.query('tp @e[type=mooshroom] 12.5 190 0.5',
                'setblock 12 190 -1 dispenser[facing=south]{Items:[{Slot:0b,id:"minecraft:shears",count:1}]}',
                'setblock 12 191 -1 redstone_block')
    bench.sprint(8)
    cow, = actors(bench, 'type=cow')
    require(all(cow[k] == group['mooshroom'][k] for k in ('lineage', 'nutrition', 'life'))
            and not actors(bench, 'type=mooshroom') and before == totals(bench), (cow, group))
    return dict(fed=group, sheared=cow, resting=resting)


def transport(bench):
    chest = 'Tame:1b,ChestedHorse:1b,Items:[{Slot:0b,id:"minecraft:hay_block",count:4}],'
    bench.query(pen(-36), 'setblock -36 189 0 grass_block',
                spawn('horse', -36, 'ride', 'Tame:1b,Passengers:[{id:"minecraft:armor_stand"}],'),
                pen(-24), spawn('donkey', -24, 'cargo', chest),
                pen(-12), 'fill -13 189 -1 -11 189 1 hay_block',
                *[spawn('mule', x, 'sterile', chest) for x in (-12.8, -11.2)],
                'fill -5 189 -3 5 194 3 stone hollow', 'setblock -4 190 0 oak_fence',
                spawn('llama', -3, 'lead', 'leash:[I;-4,190,0],'),
                spawn('llama', 2, 'follow'), 'setblock 2 189 0 hay_block',
                'execute as @e[type=!armor_stand] run jepa needs 90 0')
    bench.sprint(100)
    rider, cargo, lead, follow = (one(bench, tag) for tag in ('ride', 'cargo', 'lead', 'follow'))
    require(rider['controller'] == 'vanilla' and rider['consumed'] == '0'
            and has(bench, 'as @e[type=armor_stand] on vehicle if entity @s[type=horse]'), rider)
    require(lead['tail'] == follow['caravan'] == 'true' and follow['controller'] == 'vanilla'
            and follow['consumed'] == '0', (lead, follow))
    require(cargo['consumed'] == '0', cargo)
    bench.query('execute as @e[tag=sterile] run damage @s 1 minecraft:generic',
                'damage @e[tag=cargo,limit=1] 1 minecraft:generic')
    # AbstractHorse can rear for 20 ticks when hurt, suspending serverAiStep.
    # Observe after rearing, still within the 40-tick panic window.
    bench.sprint(28)
    scared = actors(bench, 'tag=sterile') + [one(bench, 'cargo')]
    require(all(a['goal'] == 'flee' and int(a['damage']) > 0 for a in scared), scared)
    bench.sprint(250)
    mules = actors(bench, 'type=mule')
    require(len(mules) == 2 and all(int(a['nutrition']) >= 6000 and a['ready_at'] == '0'
                                    and a['courting'] == '0' for a in mules), mules)
    loaded = actors(bench, 'nbt={ChestedHorse:1b,Items:[{id:"minecraft:hay_block",count:4}]}')
    require(len(loaded) == 3 and {a['lineage'] for a in loaded} == {a['lineage'] for a in scared}, loaded)
    return dict(rider=rider, lead=lead, follower=follow, cargo=cargo, scared=scared, sterile=mules)


def hybrid(bench):
    start = totals(bench)
    bench.query('fill -3 189 -3 3 194 3 stone hollow',
                *[spawn(kind, x, 'cross', 'Health:99f,Tame:1b,InLove:500,')
                          for x, kind in ((-.8, 'horse'), (.8, 'donkey'))])
    founders = actors(bench, 'tag=cross')
    bench.sprint(180)
    # Breeding also spawns XP orbs, whose inspect command dumps the whole census.
    result = family(founders, actors(bench, 'tag=cross') + actors(bench, 'type=mule'))
    require(result['child']['species'] == 'mule'
            and totals(bench) == dict(start, native_births=start['native_births']+1), result)
    return result


def defense(bench):
    bench.query(pen(-36), spawn('polar_bear', -36, 'fish'),
                spawn('salmon', -35, 'meal', 'NoAI:1b,'),
                pen(-18), spawn('ocelot', -18, 'hunter'),
                spawn('chicken', -17, 'meal', 'NoAI:1b,'),
                pen(0), spawn('armadillo', 0, 'shell'),
                spawn('zombie', 1, 'danger', 'NoAI:1b,'),
                pen(18), spawn('polar_bear', 17.2, 'guard'),
                'summon polar_bear 18.5 190 1.5 {Age:-24000,NoAI:1b}',
                spawn('fox', 19, 'danger', 'NoAI:1b,Health:10f,'),
                spawn('cod', 18, 'meal', 'NoAI:1b,Invulnerable:1b,', -1),
                pen(36), spawn('llama', 36, 'spit'), spawn('wolf', 37, 'danger', 'NoAI:1b,'),
                'setblock 36 189 0 hay_block',
                *[hunger(tag) for tag in ('fish', 'hunter', 'guard', 'spit')])
    bench.sprint(35)
    hunters = {tag: one(bench, tag) for tag in ('fish', 'hunter')}
    require(all(int(a['bites']) > 0 and int(a['consumed']) > 0 for a in hunters.values()), hunters)
    bench.query('fill -1 189 -1 1 189 1 dirt', 'fill -1 190 -1 1 190 1 short_grass', hunger('shell'))
    bench.sprint(55)
    curled, guard, spit = (one(bench, tag) for tag in ('shell', 'guard', 'spit'))
    require(curled['curled'] == 'true' and curled['controller'] == 'vanilla' and curled['consumed'] == '0',
            curled)
    require(not has(bench, 'if entity @e[type=fox,nbt={Health:10f}]')
            and guard['bites'] == guard['consumed'] == '0', guard)
    require(spit['consumed'] == '0' and spit['controller'] == 'vanilla', spit)
    bench.query('kill @e[type=zombie]')
    bench.sprint(220)
    open_shell = one(bench, 'shell')
    require(open_shell['curled'] == 'false' and int(open_shell['consumed']) > 0, open_shell)
    return dict(hunters=hunters, guard=guard, llama=spit, curled=curled, recovered=open_shell)


def habitat(bench):
    # Give each adult a two-block-wide lane with its own stack of dropped bamboo.
    bench.query('fill -3 189 -2 3 194 2 stone hollow', 'fill 0 190 -1 0 193 1 stone')
    for x in (-1.5, 1.5):
        bench.query(spawn('panda', x, 'pandas', 'MainGene:"normal",HiddenGene:"normal",'),
                    f'summon item {x+.5} 190 0.5 {{Item:{{id:"minecraft:bamboo",count:3}}}}')
    bench.query(hunger('pandas'))
    bench.sprint(80)
    bench.query('fill 0 190 -1 0 193 1 air')
    bench.sprint(130)
    fed = actors(bench, 'type=panda')
    require(len(fed) == 2 and all(a['nutrition'] == a['consumed'] == '9000'
                                  and a['courting'] == a['ready_at'] == '0' for a in fed), fed)
    bench.query('setblock 0 189 3 dirt', 'setblock 0 190 3 bamboo')
    bench.sprint(300)
    bred = family(fed, actors(bench, 'type=panda'))
    require(all(int(a['consumed']) - int(a['nutrition']) == 6000 for a in bred['parents']), bred)
    return dict(no_bamboo=fed, bamboo=bred)


def eggs(bench):
    # Two independent pairs. Destroy the second clutch and replace it at the
    # same coordinates. Only the intact family may pass on its parentage.
    start = totals(bench)
    for x, tag in ((-12, 'intact'), (12, 'broken')):
        bench.query(f'fill {x-3} 189 -3 {x+3} 194 3 stone hollow',
                    f'fill {x-2} 189 -2 {x+2} 189 2 moss_block',
                    *[spawn('sniffer', x+dx, tag) for dx in (-1, 1)], hunger(tag))
    bench.sprint(350)
    parents = {tag: actors(bench, 'tag='+tag) for tag in ('intact', 'broken')}
    for pair in parents.values():
        require(len(pair) == 2 and all(int(a['ready_at']) > 0 and
                int(a['consumed']) - int(a['nutrition']) == 6000 for a in pair), pair)
    require(totals(bench) == start and len(actors(bench, 'type=sniffer')) == 4, parents)
    pos, = [f'{x} 190 {z}' for x in range(10, 15) for z in range(-2, 3)
            if has(bench, f'if block {x} 190 {z} sniffer_egg')]
    bench.query(f'setblock {pos} air', f'setblock {pos} sniffer_egg')
    # Remove adults so they cannot breed a second time during the hatch interval.
    bench.query('kill @e[type=sniffer]')
    for _ in range(7):
        bench.sprint(2000)
        young = actors(bench, 'type=sniffer')
        if len(young) == 2:
            break
    inherited = {p['lineage'] for p in parents['intact']}
    require(len(young) == 2 and all(int(a['age_ticks']) < 0 for a in young)
            and sum({a['parent_a'], a['parent_b']} == inherited for a in young) == 1
            and sum(a['parent_a'] == a['parent_b'] == 'none' for a in young) == 1
            and totals(bench) == dict(start, births=start['births']+1), young)
    return dict(parents=parents, replaced=pos, young=young)


def run(bench):
    results = {}
    failures = {}
    for scene in (meals, transport, hybrid, defense, habitat, eggs):
        try:
            results[scene.__name__] = scene(bench)
        except ValueError as error:
            failures[scene.__name__] = str(error)
        bench.batch('kill @e[type=!player]')
        bench.sprint(30)
        bench.batch('kill @e[type=item]', 'fill -42 188 -4 42 194 12 air')
    require(not failures, failures)
    return results
