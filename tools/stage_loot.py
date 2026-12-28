"""One lethal JEPA bite, vanilla death loot and a second species after restart."""
import json
from zipfile import ZipFile

if __package__:
    from .stage_night import actor, hungry, require, spawn, unfed, used
else:
    from stage_night import actor, hungry, require, spawn, unfed, used


FOODS = ('carrot', 'wheat_seeds', 'flint', 'rotten_flesh', 'tropical_fish', 'bamboo', 'cooked_porkchop')
TABLE = 'DeathLootTable:"jepa:meals",'
SPENT = '{"fabric:attachments":{"mc_jepa_nano:spent_drop_v1":1b}}'


def prepare(lab):
    # Only these two cows roll the fixture table. Give parrots a food outside
    # the chicken tag so that both tag lookups are independently exercised.
    folder = lab/'bench/datapacks'
    folder.mkdir(parents=True, exist_ok=True)
    pools = [dict(rolls=1, entries=[dict(type='minecraft:item', name='minecraft:'+item)])
             for item in (*FOODS, 'leather')]
    with ZipFile(folder/'loot.zip', 'w') as pack:
        pack.writestr('pack.mcmeta', json.dumps(dict(pack=dict(description='Loot controls',
                                                                min_format=129, max_format=129))))
        pack.writestr('data/jepa/loot_table/meals.json', json.dumps(dict(type='minecraft:entity', pools=pools)))
        pack.writestr('data/minecraft/tags/item/parrot_food.json', json.dumps(dict(values=['minecraft:flint'])))


def drops(x, item):
    return f'@e[type=item,x={x},y=190,z=0,distance=..5,nbt={{Item:{{id:"minecraft:{item}"}}}}]'


def check(bench, x, item, spent, count=1):
    condition = 'if' if spent else 'unless'
    rows = bench.query(f'execute as {drops(x, item)} if data entity @s {{Item:{{count:{count}}}}} '
                       f'unless data entity @s Item.components {condition} data entity @s {SPENT} run jepa ecology')
    require(len(rows) == 1, (x, item, spent, count, rows))


def inventory(bench):
    for x in (-16, 16):
        for item in FOODS:
            check(bench, x, item, x == -16)
        check(bench, x, 'leather', False)
    # Guaranteed equipment survives as an ordinary edible stack on the bitten cow.
    check(bench, -16, 'potato', False)


def run(bench):
    before = used(bench)
    bench.query(*(f'fill {x-2} 189 -2 {x+2} 194 2 stone hollow' for x in (-16, 16)),
                spawn('wolf', -16, 190, 'hunter', 'Rotation:[-90f,0f],'), hungry('hunter'),
                spawn('cow', -15, 190, 'prey', TABLE+'Health:1f,equipment:{mainhand:{id:"minecraft:potato",count:1}},'
                      'drop_chances:{mainhand:2f},'),
                spawn('cow', 16, 190, 'control', TABLE), 'kill @e[tag=control]')
    bench.sprint(80)
    hunter = actor(bench, 'hunter')
    require(hunter['bites'] == hunter['hits'] == '1' and int(hunter['consumed']) == used(bench)-before == 3000,
            hunter)
    inventory(bench)
    return dict(hunter=hunter, spent=FOODS, fresh=(*FOODS, 'leather'), equipment='potato')


def verify_restart(bench, original):
    inventory(bench)
    before = used(bench)
    # First expose a hungry pig to just the spent drop. Then force two fresh
    # carrots into the same cell and allow vanilla to merge the fresh pair.
    bench.query('fill -1 189 -1 1 193 1 stone hollow', f'tp {drops(-16, "carrot")} 0.5 190 0.5',
                spawn('pig', 0, 190, 'scavenger'), hungry('scavenger'))
    bench.sprint(60)
    blocked = actor(bench, 'scavenger')
    unfed(blocked)
    check(bench, 0, 'carrot', True)
    require(used(bench) == before, blocked)
    bench.query('fill -1 209 -1 1 213 1 stone hollow', 'tp @e[tag=scavenger] 0.5 210 0.5',
                f'tp {drops(16, "carrot")} 0.5 190 0.5',
                'summon item 0.5 190 0.5 {Item:{id:"minecraft:carrot",count:1}}')
    bench.sprint(80)
    check(bench, 0, 'carrot', True)
    check(bench, 0, 'carrot', False, 2)
    bench.query('tp @e[tag=scavenger] 0.5 190 0.5')
    bench.sprint(100)
    fed = actor(bench, 'scavenger')
    require(fed['lineage'] == blocked['lineage'] and fed['last_meal'] == 'item'
            and int(fed['consumed']) == used(bench)-before == 6000, fed)
    check(bench, 0, 'carrot', True)
    return dict(blocked=blocked, fed=fed, merged_fresh=2, spent_remaining=1)
