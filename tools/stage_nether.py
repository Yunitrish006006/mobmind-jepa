"""Stage 6. Isolated Nether fixtures in the frozen FULL overworld."""
if __package__:
    from .stage_night import actor, fields, hungry, require, spawn, unfed, used
    from . import stage_transitions as changes
else:
    from stage_night import actor, fields, hungry, require, spawn, unfed, used
    import stage_transitions as changes


IMMUNE = 'IsImmuneToZombification:1b,'
PIGLIN = IMMUNE + 'CanPickUpLoot:1b,'


def check(bench, condition):
    require(bench.query('execute ' + condition + ' run jepa ecology'), condition)


def transitions(bench):
    start = changes.snapshot(bench)
    bench.query('jepa rebirth chance 100',
                *(f'fill {x-3} 189 -3 {x+3} 194 3 stone hollow' for x in (-30, -10, 10, 30)),
                changes.spawn('hoglin', -30, 'TimeInOverworld:299,'),
                changes.spawn('piglin', -10, 'TimeInOverworld:299,'),
                spawn('piglin_brute', 10, 190, 'guard', IMMUNE),
                changes.spawn('magma_cube', 30, 'Size:1,'))
    original = changes.snapshot(bench)
    require(len(original['entities']) == 3, original)
    parent = changes.one(original, 'magma_cube')
    bench.query('kill @e[type=magma_cube]')
    bench.sprint(28)
    final = changes.snapshot(bench)
    changes.counter_check(start, final, 1, 0, 0)
    # The converted mobs are vanilla. Read their saved attachments directly.
    for old, new in (('hoglin', 'zoglin'), ('piglin', 'zombified_piglin')):
        lineage = changes.one(original, old)['lineage']
        entity = f'@e[type={new},limit=1]'
        check(bench, f'if data entity {entity} ' + '{"fabric:attachments":{"mc_jepa_nano:prey_v1":6000,'
              '"mc_jepa_nano:nutrition_v1":{reserve:7333,readyAt:987654L}}}')
        prefix = '{"species":"' + new + '","lineage":"'
        bench.query(f'data modify storage jepa:test lineage set string entity {entity} '
                    f'"fabric:attachments"."mc_jepa_nano:mind_v1" {len(prefix)} {len(prefix)+36}')
        check(bench, 'if data storage jepa:test {lineage:"' + lineage + '"}')
    children = list(final['entities'].values())
    require(2 <= len(children) <= 4 and all(
        m['species'] == 'magma_cube' and m['parent_a'] == parent['lineage']
        and m['life'] == '1' and m['hunger'] == '0.0' for m in children)
        and sum(int(m['nutrition']) for m in children) == changes.RESERVE, final)
    spent = 12000 - (12000-changes.PREY_USED)//len(children)
    rows = bench.query('execute as @e[type=magma_cube] if data entity @s '
                       '{"fabric:attachments":{"mc_jepa_nano:prey_v1":' + str(spent) + '}} run jepa inspect')
    require({fields(r)['lineage'] for r in rows if r.startswith('id=')} == set(final['entities']), (spent, rows))
    bench.query('jepa rebirth chance 0')
    return dict(original=original, final=final, child_prey_used=spent)


def feeding(bench):
    before = used(bench)
    bench.query('fill -34 219 -2 -26 223 2 stone hollow',
                'fill -31 219 -1 -29 219 1 crimson_nylium',
                'setblock -30 220 0 crimson_fungus', 'setblock -31 220 0 warped_fungus',
                spawn('hoglin', -30, 220, 'grazer', IMMUNE), hungry('grazer'),
                'fill -11 218 -1 -8 225 1 stone', 'fill -10 220 0 -10 224 0 air',
                'setblock -10 219 0 lava', 'setblock -9 219 0 warped_nylium',
                'setblock -9 220 0 warped_fungus',
                spawn('strider', -10, 220, 'mount', 'Passengers:[{id:"minecraft:armor_stand",Tags:["rider"]}],'),
                hungry('mount'), 'fill 9 219 -1 11 223 1 stone hollow',
                spawn('piglin', 10, 220, 'trade', PIGLIN), hungry('trade'),
                'summon item 10.5 220 0.5 {Item:{id:"minecraft:gold_ingot",count:1}}',
                'fill 29 218 -1 31 224 1 stone hollow', 'setblock 30 219 0 lava',
                spawn('magma_cube', 30, 220, 'hot', 'Size:0,'))
    bench.sprint(20)
    check(bench, 'if items entity @e[tag=trade,limit=1] weapon.offhand gold_ingot')
    check(bench, 'as @e[tag=mount] on passengers if entity @s[tag=rider]')
    bench.sprint(140)
    check(bench, 'unless items entity @e[tag=trade,limit=1] weapon.offhand gold_ingot')
    check(bench, 'if entity @e[type=item,x=10,y=220,z=0,distance=..4]')
    tags = ('trade', 'grazer', 'mount', 'hot')
    blocked = {tag: actor(bench, tag) for tag in tags}
    for mob in blocked.values():
        unfed(mob)
    require(used(bench) == before and blocked['hot']['hunger'] == '0.0', blocked)
    bench.query('setblock -31 220 0 air', 'tp @e[tag=grazer] -29.5 220 0.5',
                'kill @e[tag=rider]', 'summon item 10.5 220 0.5 {Item:{id:"minecraft:porkchop",count:1}}')
    bench.sprint(50)
    opened = {tag: actor(bench, tag) for tag in tags}
    unfed(opened['hot'])
    require(opened['trade']['last_meal'] == 'item' and opened['trade']['consumed'] == '3000', opened)
    for tag in ('grazer', 'mount'):
        m = opened[tag]
        require(m['last_meal'] == 'block' and int(m['consumed']) == int(m['nutrition']) > 0, opened)
    require(used(bench)-before == sum(int(m['consumed']) for m in opened.values()), opened)
    # End both meals before testing the next food_used delta.
    bench.query("setblock -30 220 0 air", "setblock -9 220 0 air")
    return dict(blocked=blocked, opened=opened)


def hunt(bench):
    before = used(bench)
    bench.query('fill -3 239 -2 3 244 2 stone hollow',
                spawn('piglin', -1, 240, 'left', PIGLIN), spawn('piglin', 1, 240, 'right', PIGLIN),
                hungry('left'), hungry('right'),
                spawn('hoglin', 0, 240, 'young', 'Age:-24000,NoAI:1b,'))
    bench.sprint(40)
    for tag in ('left', 'right'):
        unfed(actor(bench, tag))
    # Only one bite remains in this victim's budget. The kill drops actual
    # pork that neither native pickup nor a second hungry hunter may reclaim.
    bench.query('kill @e[tag=young]',
                spawn('hoglin', 0, 240, 'prey', 'NoAI:1b,Health:1f,"fabric:attachments":{"mc_jepa_nano:prey_v1":11000},'))
    bench.sprint(80)
    hunters = [actor(bench, tag) for tag in ('left', 'right')]
    require(sum(int(m['bites']) for m in hunters) == 1 and sum(int(m['consumed']) for m in hunters) == 1000
            and used(bench)-before == 1000, hunters)
    check(bench, 'as @e[type=item,x=0,y=240,z=0,distance=..6] if data entity @s '
          '{Item:{id:"minecraft:porkchop"},"fabric:attachments":{"mc_jepa_nano:spent_drop_v1":1b}}')
    return hunters


def cubes(bench):
    before = used(bench)
    # A size-one cube can be swallowed. The larger cube at equal distance
    # should continue towards heat even when the frog is visible.
    bench.query('fill -6 259 -2 6 264 2 stone hollow', 'setblock -5 259 0 magma_block',
                'setblock 5 259 0 magma_block', spawn('frog', 0, 260, 'watch', 'NoAI:1b,'),
                spawn('magma_cube', -2, 260, 'tiny', 'Size:0,'),
                spawn('magma_cube', 2, 260, 'large', 'Size:1,'),
                'fill 16 259 -2 22 264 2 stone hollow', 'fill 20 260 -1 20 263 1 stone',
                'setblock 21 259 0 magma_block', spawn('magma_cube', 18, 260, 'wall', 'Size:1,'))
    bench.sprint(3)
    states = {}
    for tag in ('tiny', 'large', 'hot', 'wall'):
        rows = bench.query(f'execute as @e[tag={tag}] run jepa inspect')
        observed, = [fields(r) for r in rows if r.startswith('id=')]
        states[tag] = {k: observed[k] for k in ('goal', 'seen', 'hunger', 'consumed')}
    require(states['tiny']['goal'] == 'flee' and states['tiny']['seen'] == 'frog'
            and states['large']['goal'] == 'return' and states['wall']['goal'] != 'return'
            and states['hot']['goal'] != 'flee'
            and all(s['hunger'] == '0.0' and s['consumed'] == '0' for s in states.values())
            and used(bench) == before, states)
    return states


def run(bench):
    return dict(transitions=transitions(bench), feeding=feeding(bench), hunt=hunt(bench), cubes=cubes(bench))
