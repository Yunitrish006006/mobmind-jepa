"""Generate the local play server's vanilla, non-operator guided tour."""
import json
from zipfile import ZipFile, ZIP_DEFLATED

# Eight exhibits per row. The six sections below group by behavior, with the
# chapter boundaries independent of the physical walkways.
GROUPS = (
    ('草地與林緣','green','cow sheep pig chicken rabbit fox wolf'),
    ('村落與夜間','gold','villager zombie cat zombie_villager husk frostbite spider cave_spider'),
    ('飛行與濕地','aqua','bat slime bee parrot frog tadpole turtle axolotl'),
    ('海洋與河流','blue','cod salmon tropical_fish pufferfish squid glow_squid dolphin nautilus drowned'),
    ('森林與山地','yellow','horse donkey mule camel llama goat mooshroom panda armadillo sniffer polar_bear ocelot'),
    ('地獄生態','red','hoglin piglin strider magma_cube'),
)
KINDS = [kind for _,_,group in GROUPS for kind in group.split()]
WATER = set(GROUPS[3][2].split()) | {'axolotl','tadpole'}
NIGHT = {'bat','zombie','zombie_villager','frostbite','husk','drowned','cave_spider','glow_squid','spider'}
PREDATORS = dict(wolf='sheep', cat='rabbit', frog='slime', axolotl='cod', polar_bear='salmon',
                 ocelot='chicken', **{k:'villager' for k in ('zombie','zombie_villager','husk','frostbite','drowned')})
DROPS = dict(parrot='wheat_seeds',piglin='porkchop',dolphin='cod',nautilus='salmon',spider='rotten_flesh')
PAIRS = set('cow sheep pig chicken rabbit fox wolf bee turtle frog axolotl camel goat mooshroom panda armadillo sniffer ocelot hoglin strider villager horse donkey'.split())
TIPS = {
    'cow':'看兩頭成牛吃草、配對。幼牛需要時間長大。',
    'sheep':'剪過毛的羊吃草時會長回羊毛。',
    'wolf':'觀察野狼追獵。用骨頭馴服後可命令牠坐下。',
    'villager':'放置工作站、交易或送出胡蘿蔔，觀察庫存與床位。',
    'zombie_villager':'用飛濺虛弱藥水與金蘋果治療，觀察身分延續。',
    'fox':'先觀察吃莓果，再移除莓果並放一隻雞。',
    'bee':'觀察採花和返巢，留意巢內的蜂蜜量。',
    'piglin':'豬肉是食物。試著遞出金錠觀察交易。',
    'hoglin':'種下扭曲蕈菇，觀察豬布獸避開它。',
    'strider':'可試著裝鞍，手持扭曲蕈菇釣竿在岩漿上騎乘。',
    'turtle':'觀察水中取食和回沙灘產卵，孵化需要時間。',
    'frog':'觀察吞食小型史萊姆和在岸邊產卵。',
    'dolphin':'觀察海豚拾食和浮上水面換氣。',
    'tropical_fish':'用水桶裝魚再放出，檢查花色與營養。',
    'sniffer':'留意地面上的蛋，孵化後才算新生命。',
    'mule':'可馴服、裝箱和騎乘。騾子不會配對。',
    'pig':'觀察挖取成熟胡蘿蔔，或試著丟下馬鈴薯。',
    'chicken':'觀察草叢覓食，再丟出小麥種子。',
    'rabbit':'留意跳躍與啃食胡蘿蔔。加入狐狸觀察躲避。',
    'cat':'觀察追兔。試試用生魚馴服，讓貓坐下。',
    'zombie':'觀察追擊村民，放上玻璃牆比較視線中斷後的行為。',
    'husk':'觀察追擊村民。長時間浸水會開始轉換。',
    'frostbite':'觀察牠追擊村民時的命中和營養變化。',
    'spider':'觀察草叢覓食，試著丟出腐肉。',
    'cave_spider':'觀察利用蜘蛛網覓食，試著在牆上放發光地衣。',
    'bat':'觀察葉叢覓食與倒掛，試著加一排花。',
    'slime':'吃完苔蘚後看消化倒數。落地排泄時可以撿到一顆史萊姆球。',
    'parrot':'丟出種子觀察拾食，或試試馴服。',
    'tadpole':'觀察水中覓食，餵食史萊姆球可加速成長。',
    'axolotl':'觀察水下追獵鱈魚。試試用水桶帶走再放回。',
    'cod':'觀察水中覓食，再加入六角恐龍觀察逃生。',
    'salmon':'觀察魚群覓食。試著用玻璃分隔魚群。',
    'pufferfish':'觀察水中覓食，加入威脅觀察膨脹。',
    'squid':'觀察噴射移動，試著在水中加入守衛。',
    'glow_squid':'透過遮光玻璃觀察游動。試著在水中加入守衛。',
    'nautilus':'丟出生魚觀察進食。試著馴服後裝鞍。',
    'drowned':'觀察水下追擊。村民可能溺水，可再次觀察補充獵物。',
    'horse':'觀察草地和乾草捆取食，試試馴服、裝鞍或引入驢。',
    'donkey':'馴服後可裝箱。試試引入已馴服的馬繁殖騾子。',
    'llama':'觀察覓食，加入其他駱馬，牽繩帶頭組成商隊。',
    'goat':'觀察覓食與跳躍。放下障礙物或加入其他生物。',
    'mooshroom':'觀察菌絲土覓食。用剪刀剪菇，觀察轉換。',
    'panda':'觀察吃竹子。移走竹林再比較求偶狀態。',
    'armadillo':'觀察在草叢覓食，加入殭屍觀察蜷縮。',
    'camel':'觀察靠近仙人掌進食，試著裝鞍騎乘。',
    'polar_bear':'觀察捕魚。可用生怪蛋加入幼熊。',
    'ocelot':'觀察追雞。試著丟出生魚觀察取食。',
    'magma_cube':'觀察趨熱和分裂。岩漿立方怪不需要進食。',
}
WOOD = ('oak','spruce','birch','dark_oak','cherry','acacia','jungle','mangrove')
BASE = 302


def title(kind):
    return dict(translate='entity.minecraft.'+kind)


def button(label,n,color='aqua'):
    body=dict(text=label) if isinstance(label,str) else label.copy()
    return dict(body,color=color,underlined=True,click_event=dict(action='run_command',command=f'/trigger safari set {n}'))


def say(*parts):
    return 'tellraw @s '+json.dumps(dict(text='',extra=parts),ensure_ascii=False,separators=(',',':'))


def spot(i):
    return 16*(i%8),16*(i//8)


def pool_surfaces():
    # Inclusive X/Z bounds of the exposed water, including farm irrigation.
    for i,kind in enumerate(KINDS):
        x,z=spot(i)
        if kind in WATER:
            yield kind,(x+2,z+2,x+13,z+11)
        elif kind in ('frog','turtle','polar_bear'):
            yield kind,(x+2,z+2,x+13,z+6)
        elif kind in ('pig','rabbit'):
            yield kind,(x+2,z+6,x+13,z+6)


def protect_pools():
    # ServerLevel.tickPrecipitation reads the biome ABOVE the water. Set
    # both that block and the surface, without changing the terrain below.
    for _,(x,z,x2,z2) in pool_surfaces():
        yield f'fillbiome {x} {BASE} {z} {x2} {BASE+1} {z2} minecraft:plains'
        yield f'fill {x} {BASE} {z} {x2} {BASE} {z2} minecraft:water replace minecraft:ice'
    yield 'data modify storage safari:state pools_v1 set value 1b'


def station(i,kind):
    # Occupy one chunk well above terrain in the dedicated new world.
    x,z=spot(i)
    def box(x1,y1,z1,x2,y2,z2,block):
        return f'fill {x+x1} {BASE+y1} {z+z1} {x+x2} {BASE+y2} {z+z2} {block}'
    def place(dx,dy,dz,block):
        return f'setblock {x+dx} {BASE+dy} {z+dz} {block}'
    wood=WOOD[i%8]
    is_pool=kind in WATER
    nether=kind in GROUPS[-1][2].split()
    deep=-3 if is_pool or kind=='strider' else 0
    floor={'pig':'farmland[moisture=7]','rabbit':'farmland[moisture=7]','slime':'moss_block',
           'sniffer':'moss_block','camel':'sandstone','mooshroom':'mycelium','hoglin':'crimson_nylium',
           'piglin':'polished_blackstone','turtle':'sand','polar_bear':'snow_block'}.get(kind,'grass_block')
    if is_pool:floor='prismarine_bricks'
    if kind in ('strider','magma_cube'):floor='blackstone'
    yield box(0,-5,0,15,12,15,'air')
    yield box(0,-4,0,15,0,15,'deepslate_tiles')
    yield box(0,1,0,15,3,15,"polished_blackstone" if nether else wood+'_planks')
    yield box(1,-3,1,14,5,12,'tinted_glass' if kind=='glow_squid' else 'glass')
    yield box(2,deep+1,2,13,5,11,'air')
    yield box(2,deep,2,13,deep,11,floor)
    if is_pool or kind=='strider':
        yield box(2,deep+1,2,13,0,11,'water' if is_pool else 'lava')
        yield box(2,deep,2,13,deep,2,'sea_lantern' if is_pool and kind!='glow_squid' else floor)
    if is_pool:yield box(3,1,13,12,3,14,'glass')
    if kind in NIGHT or nether or kind in ('bee','parrot'):
        top='tinted_glass' if kind=='glow_squid' else 'deepslate_tiles' if kind in NIGHT or nether else 'glass'
        yield box(1,6,1,14,6,12,top)
    for dx in (1,14):
        for dz in (1,12):
            yield box(dx,4,dz,dx,6,dz,'polished_blackstone_bricks' if nether else 'stripped_'+wood+'_log')
            yield place(dx,7,dz,'soul_lantern' if nether else 'lantern')
    if kind!='glow_squid':
        for dx in (3,12):
            yield place(dx,0 if not deep else deep,3,'shroomlight')
    if kind in ('horse','donkey','llama','mule'):
        yield box(6,0,6,9,0,7,'hay_block')
    if kind in ('pig','rabbit'):
        yield box(2,0,6,13,0,6,'water')
        yield box(3,1,7,12,1,9,'carrots[age=7]')
    if kind in ('chicken','armadillo','spider'):
        yield box(3,1,7,12,1,9,'short_grass')
    if kind in ('bee','fox'):
        yield box(3,1,7,12,1,8,'dandelion' if kind=='bee' else 'sweet_berry_bush[age=3]')
        if kind=='bee':yield place(7,1,4,'beehive[facing=south]')
    if kind=='camel':
        for dx in (5,10):
            yield place(dx,0,5,'sand')
            yield place(dx,1,5,'cactus')
    if kind=='panda':
        for dx in (4,6,9,11):yield box(dx,1,5,dx,4,5,'bamboo')
    if kind=='bat':yield box(4,1,6,11,1,8,'oak_leaves[persistent=true]')
    if kind=='cave_spider':yield box(4,1,7,11,1,7,'cobweb')
    if kind=='magma_cube':yield box(6,0,4,10,0,5,'magma_block')
    if kind=='hoglin':yield box(3,1,7,12,1,8,'crimson_fungus')
    if kind=='strider':
        yield box(2,0,5,13,0,5,'warped_nylium')
        yield box(3,1,5,12,1,5,'warped_fungus')
    if kind in ('frog','turtle','polar_bear'):
        yield box(2,0,2,13,0,6,'water')
        if kind=='turtle':yield box(3,0,3,12,0,5,'seagrass')
    if kind=='villager':
        for dx in (4,7,10):
            yield place(dx,1,4,'red_bed[part=foot,facing=north]')
            yield place(dx,1,3,'red_bed[part=head,facing=north]')
        yield place(3,1,8,'composter')
    if not is_pool and not nether and kind not in ('pig','rabbit','camel','turtle'):
        yield box(2,1,2,2,3,2,'oak_log')
        yield box(2,4,2,4,4,4,'oak_leaves[persistent=true]')
        yield box(2,5,2,3,5,3,'oak_leaves[persistent=true]')
    label=json.dumps(title(kind),ensure_ascii=False)
    yield (f'summon text_display {x+8} 307.7 {z+12.4} '
           f'{{Tags:["mm_label"],billboard:"center",text:{label},background:1800000000}}')


def selector(i,kind):
    x,z=spot(i)
    return f'@e[type={kind},x={x+1},y=297,z={z+1},dx=13,dy=16,dz=11]'


def populate(i,kind):
    x,z=spot(i)
    extra={
        'sheep':'Sheared:1b,','turtle':f'home_pos:[I;{x+8},303,{z+8}],',
        'villager':'CanPickUpLoot:1b,Inventory:[{id:"minecraft:carrot",count:24}],',
        'hoglin':'IsImmuneToZombification:1b,','piglin':'IsImmuneToZombification:1b,',
        'magma_cube':'Size:1,','slime':'Size:1,','bat':'BatFlags:0b,',
        'ocelot':'Trusting:1b,','camel':'LastPoseTick:1L,',
    }.get(kind,'')
    count=2 if kind in PAIRS else 3 if kind in ('cod','salmon','tropical_fish') else 1
    y=301 if kind in WATER else 303
    for index,dx in enumerate({1:[8],2:[5,10],3:[5,8,10]}[count]):
        data=extra
        if kind=='tropical_fish':data+=f'Variant:{[65536,117899265,16778497][index]},'
        yield (f'summon {kind} {x+dx+.5} {y} {z+8.5} '
               f'{{{data}Age:0,PersistenceRequired:1b,Tags:["mm_guest"]}}')


def feed(i,kind):
    x,z=spot(i)
    target=selector(i,kind)
    yield f'execute unless entity {target} run function safari:new/{kind}'
    if kind!='magma_cube':
        yield f'execute as {target} if entity @s[tag=mm_guest] run tag @s add mm_meal'
    if kind in DROPS:
        y=301 if kind in WATER else 303
        yield (f'execute unless entity {selector(i,"item")} run summon item {x+8.5} {y} {z+8.5} '
               f'{{Item:{{id:"minecraft:{DROPS[kind]}",count:4}}}}')
    if kind in PREDATORS:
        prey=PREDATORS[kind]
        yield f'execute unless entity {selector(i,prey)} run function safari:prey/{kind}'


def prey_group(i,kind):
    x,z=spot(i)
    prey=PREDATORS[kind]
    count=6 if kind=='frog' else 2 if kind in PAIRS else 1
    for j in range(count):
        px=(5 if j%2==0 else 10)+j//2
        y=301 if kind in WATER else 302 if kind=='polar_bear' else 303
        yield (f'summon {prey} {x+px+.5} {y} {z+(5.5 if kind=="polar_bear" else 9.5)} '
               '{Size:0,PersistenceRequired:1b,Tags:["mm_prey"]}')


def menu():
    yield say(dict(text='  ◆  MobMind   生態觀察站',color='gold',bold=True))
    for n,(label,color,group) in enumerate(GROUPS,1):
        line=[dict(text=f'{n}  ',color='dark_gray')]
        for kind in group.split():
            line.extend([button(title(kind),10+KINDS.index(kind),color),' '])
        yield say(*line)
    yield say(button('下一站',61),'   ',button('再觀察一次',62),'   ',button('切換資訊',63),'   ',
              button('野外生存',64,'green'))
    yield say(dict(text='[鎖定目標]',color='gold',underlined=True,click_event=dict(action='run_command',command='/jepa lock')),
              '   ',dict(text='[解除鎖定]',color='aqua',underlined=True,click_event=dict(action='run_command',command='/jepa unlock')),
              '   ',dict(text='[生物資訊欄]',color='green',underlined=True,click_event=dict(action='run_command',command='/jepa hud')))
    yield say(dict(text='按 T 點選物種  ·  /safari 重開選單  ·  選擇展區會切回創造模式',color='gray'))


def functions():
    # On a fresh play world wait for every chunk before constructing the
    # galleries. Never rebuild scenery on a normal save/restart or datapack reload.
    yield 'load',['execute unless data storage safari:state ready run function safari:init',
                  'execute if data storage safari:state ready unless data storage safari:state pools_v1 '
                  'in minecraft:overworld run function safari:pools/start']
    yield 'pools/protect',list(protect_pools())
    # Legacy worlds need all water chunks once. Remember only tickets we added,
    # even if the pack reloads partway through the upgrade.
    pools={k:(x,z) for k,(x,z,_,_) in pool_surfaces()}
    yield 'pools/start',[
        *(f'execute unless data storage safari:state tickets.{k} store success storage safari:state '
          f'tickets.{k} byte 1 run forceload add {x} {z}' for k,(x,z) in pools.items()),
        'schedule function safari:pools/wait 1s replace']
    wet_checks=' '.join(f'if loaded {x} {BASE} {z}' for x,z in pools.values())
    yield 'pools/wait',[
        f'execute in minecraft:overworld {wet_checks} run function safari:pools/upgrade',
        'execute unless data storage safari:state pools_v1 run schedule function safari:pools/wait 1s replace']
    yield 'pools/upgrade',[
        'function safari:pools/protect',
        *(f'execute if data storage safari:state tickets{{{k}:1b}} run forceload remove {x} {z}'
          for k,(x,z) in pools.items()),
        'data remove storage safari:state tickets']
    yield 'init',['scoreboard objectives add safari trigger','scoreboard objectives add mm_last dummy',
                  'execute in minecraft:overworld run forceload add 0 0 127 95',
                  'schedule function safari:wait 1s replace']
    checks=' '.join(f'if loaded {x} 302 {z}' for x,z in map(spot,range(len(KINDS))))
    yield 'wait',[f'execute in minecraft:overworld {checks} run function safari:build',
                  'execute unless data storage safari:state ready run schedule function safari:wait 1s replace']
    yield 'build',[*(f'function safari:build/{k}' for k in KINDS),
                   'function safari:pools/protect',
                   'setworldspawn 8 306 14 180 30','forceload remove 0 0 127 95',
                   'data modify storage safari:state ready set value 1b','say MobMind 48 stations ready']
    yield 'tick',['execute if data storage safari:state ready as @a[tag=!mm_joined] run function safari:join',
                  'execute as @a[scores={safari=1..}] at @s run function safari:select',
                  'execute as @a[scores={safari=..-1}] run scoreboard players set @s safari 0',
                  'execute as @a[tag=mm_wait] at @s if loaded ~ ~ ~ run function safari:arrive',
                  'scoreboard players enable @a safari']
    yield 'join',['tag @s add mm_joined','tag @s add mm_hud','scoreboard players set @s safari 10',
                  'function safari:menu']
    yield 'menu',list(menu())
    yield 'toggle',['tag @s[tag=mm_hud] add mm_off','tag @s remove mm_hud',
                    'tag @s[tag=!mm_off] add mm_hud','tag @s remove mm_off']
    yield 'wild',['tag @s remove mm_wait','execute in minecraft:overworld run spreadplayers 640 640 1 80 false @s',
                  'gamemode survival @s',say('已進入野外。',button('回觀察站',62),'  可隨時用 /safari 選擇物種。')]
    yield 'select',['execute if score @s safari matches 1 run function safari:menu',
                    'execute if score @s safari matches 63 run function safari:toggle',
                    'execute if score @s safari matches 64 run function safari:wild',
                    'execute if score @s safari matches 62 run scoreboard players operation @s safari = @s mm_last',
                    'execute if score @s safari matches 61 run function safari:next',
                    *(f'execute if score @s safari matches {i+10} run function safari:go/{k}' for i,k in enumerate(KINDS)),
                    'scoreboard players set @s safari 0']
    yield 'next',['scoreboard players operation @s safari = @s mm_last','scoreboard players add @s safari 1',
                  f'execute if score @s safari matches {10+len(KINDS)}.. run scoreboard players set @s safari 10']
    yield 'arrive',['tag @s remove mm_wait',
                    *(f'execute if score @s mm_last matches {i+10} run function safari:view/{k}' for i,k in enumerate(KINDS))]
    for i,kind in enumerate(KINDS):
        x,z=spot(i)
        yield 'build/'+kind,list(station(i,kind))
        yield 'new/'+kind,list(populate(i,kind))
        yield 'feed/'+kind,list(feed(i,kind))
        if kind in PREDATORS:yield 'prey/'+kind,list(prey_group(i,kind))
        yield 'go/'+kind,['gamemode creative @s',f'scoreboard players set @s mm_last {i+10}',
                          f'execute in minecraft:overworld run tp @s {x+8.5} 306 {z+14.5} 180 {45 if kind in WATER else 30}',
                          'tag @s add mm_wait']
        label,color=next((name,c) for name,c,g in GROUPS if kind in g.split())
        hint=TIPS[kind]
        yield 'view/'+kind,[f'function safari:feed/{kind}',
                            say(dict(text=f'{i+1:02d} / 48   {label}   ',color=color),title(kind),'   ',hint),
                            say(button('物種地圖',1),'   ',button('再次觀察',62),'   ',button('下一站 →',61,'gold'))]


def write_pack(dest):
    with ZipFile(dest,'w',ZIP_DEFLATED) as pack:
        pack.writestr('pack.mcmeta',json.dumps(dict(pack=dict(description='MobMind field stations',
                                                         min_format=129,max_format=129))))
        for tag in ('load','tick'):
            pack.writestr(f'data/minecraft/tags/function/{tag}.json',json.dumps(dict(values=['safari:'+tag])))
        for name,lines in functions():
            pack.writestr(f'data/safari/function/{name}.mcfunction','\n'.join(lines)+'\n')
