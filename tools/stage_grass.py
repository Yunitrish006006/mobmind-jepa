"""Grassland access, shared resources and birth checks. No artificial love state."""
from ecology_population import fields, require
from ecology_species import family


def inspect(bench, selector):
    keys='species goal seen nutrition consumed hunger age_ticks ready_at courting lineage life parent_a parent_b traits jumps bites hits damage sheared last_meal forecasts'.split()
    return [{k:v for k,v in fields(r).items() if k in keys} for r in
            bench.query(f'execute as @e[{selector}] run jepa inspect') if r.startswith('id=')]


def pen(x):
    return f'fill {x-2} 189 -2 {x+2} 194 2 stone hollow'


def spawn(kind,x,tag,extra='',z=0):
    return (f'summon {kind} {x+.5} 190 {z+.5} '
            f'{{{extra}OnGround:1b,Age:0,PersistenceRequired:1b,Tags:["{tag}"]}}')


def stock(bench,x,kind='cow'):
    row,=[fields(r) for r in bench.query(f'execute positioned {x} 189 0 run jepa ecology stock {kind} 0')
          if r.startswith('stock=')]
    return int(row['remaining'])


def shared(bench):
    # Hold terrain constant to isolate the resource recovery clock.
    bench.query("gamerule minecraft:mob_griefing false")
    # Isolate two adults above the same block. The sheep must not grow
    # wool by invoking a separate, free vanilla grazing action.
    bench.query('fill -1 189 -1 1 193 1 stone hollow','setblock 0 189 0 grass_block',
                spawn('cow',0,'herd'), spawn('sheep',0,'herd','Sheared:1b,'),
                'execute as @e[tag=herd] run jepa needs 95 0')
    bench.sprint(55)
    mixed=inspect(bench,'tag=herd')
    require(len(mixed)==2 and all(0<int(a['consumed'])<12000 for a in mixed)
            and sum(int(a['consumed']) for a in mixed)==12000
            and stock(bench,0)==stock(bench,0,'sheep')==0,mixed)
    sheep,=[a for a in mixed if a['species']=='sheep']
    require(sheep['sheared']=='false',sheep)
    bench.sprint(250)
    recovering=stock(bench,0)
    require(0<recovering<3000 and sum(int(a['consumed']) for a in inspect(bench,'tag=herd'))==12000,recovering)
    bench.sprint(450)
    final=inspect(bench,'tag=herd')
    require(sum(int(a['consumed']) for a in final)>12000,final)
    bench.query("gamerule minecraft:mob_griefing true")
    return dict(empty=mixed,closed=recovering,renewed=final)


def access(bench):
    for x,kind,block,tag in ((-36,'pig','carrots[age=7]','pigfood'),(-24,'pig','carrots[age=7]','wall'),
                             (-12,'chicken','short_grass','grass'),(12,'rabbit','carrots[age=7]','hop')):
        bench.query(pen(x),f'fill {x-1} 189 1 {x+1} 189 1 '+('dirt' if kind=='chicken' else 'farmland'),
                    f'fill {x-1} 190 1 {x+1} 190 1 {block}',spawn(kind,x,tag,z=-1),
                    f'execute as @e[tag={tag}] run jepa needs 95 0')
    bench.query('fill -25 190 0 -23 193 0 stone')
    for x,kind,food in ((24,'pig','potato'),(36,'chicken','wheat_seeds')):
        bench.query(pen(x),spawn(kind,x,kind),f'execute as @e[tag={kind}] run jepa needs 95 0',
                    f'summon item {x+.5} 190 0.5 {{Item:{{id:"minecraft:{food}",count:2}}}}')
    bench.sprint(160)
    groups={key:inspect(bench,'tag='+key)[0] for key in ('pigfood','wall','grass','hop','pig','chicken')}
    for key,c in groups.items():
        if key=='wall':
            require(int(c['consumed'])==0,c)
        elif key in ('pig','chicken'):
            require(int(c['consumed'])==6000 and c['last_meal']=='item',c)
        else:
            require(int(c['consumed'])>=6000 and c['last_meal']=='block',c)
    require(int(groups['hop']['jumps'])>0,groups['hop'])
    return groups


def choice(bench):
    # Keep both fox prey stationary. Wolves also exercise the managed-prey check.
    for x,kind,prey,tag in ((-36,'fox','chicken','berry'),(-24,'fox','chicken','hunt'),
                            (-12,'wolf','sheep','sheep'),(12,'wolf','cow','cow'),
                            (24,'wolf','rabbit','rabbit')):
        bench.query(pen(x),spawn(kind,x,tag),spawn(prey,x,'prey','NoAI:1b,' if kind=='fox' else '',1),
                    f'execute as @e[tag={tag}] run jepa needs 90 0')
    bench.query('setblock -36 189 0 dirt','setblock -36 190 0 sweet_berry_bush[age=3]')
    bench.sprint(45)
    results={k:inspect(bench,'tag='+k)[0] for k in ('berry','hunt','sheep','cow','rabbit')}
    require(results['berry']['last_meal']=='block' and results['berry']['bites']=='0',results)
    require(all(int(c['bites'])>0 for k,c in results.items() if k!='berry'),results)
    return results


def escape(bench):
    for x,kind in ((-36,'sheep'),(-12,'rabbit'),(12,'sheep'),(36,'rabbit')):
        bench.query(pen(x),spawn(kind,x,'open' if x<0 else 'blocked',z=-1),
                    spawn('wolf',x,'danger','NoAI:1b,',1))
        if x>0:
            bench.query(f'fill {x-1} 190 0 {x+1} 193 0 stone')
    bench.query('execute as @e[tag=!danger] run jepa needs 0 0')
    bench.sprint(5)
    groups={key:inspect(bench,'tag='+key) for key in ('open','blocked')}
    require(all(len(v)==2 for v in groups.values()),groups)
    require(all(a['goal']=='flee' and a['seen']=='wolf' for a in groups['open']),groups)
    require(all(a['goal']!='flee' and a['forecasts']=='0' for a in groups['blocked']),groups)
    return groups


def births(bench):
    kinds=('sheep','pig','chicken','rabbit','fox')
    for x,kind in zip((-36,-18,0,18,36),kinds):
        base,plant={'sheep':('grass_block',None),'pig':('farmland','potatoes[age=7]'),
                    'chicken':('dirt','short_grass'),'rabbit':('grass_block',None),
                    'fox':('dirt','sweet_berry_bush[age=2]')}[kind]
        bench.query(pen(x), f'fill {x-1} 189 -1 {x+1} 189 1 {base}')
        if plant:
            bench.query(f'fill {x-1} 190 -1 {x+1} 190 1 {plant}')
        bench.query(spawn(kind,x-1,'parent'),spawn(kind,x+1,'parent'))
    bench.query('execute as @e[tag=parent] run jepa needs 90 0')
    before={kind:inspect(bench,'type='+kind) for kind in kinds}
    bench.sprint(500)
    result={}
    for kind in kinds:
        group=family(before[kind],inspect(bench,'type='+kind))
        require(all(int(a['consumed'])==int(a['nutrition'])+6000 and int(a['age_ticks'])>0
                    for a in group['parents']),group)
        result[kind]=group
    return result


def clear(bench):
    bench.batch('kill @e[type=!player]')
    bench.sprint(30)
    bench.batch('kill @e[type=item]','fill -40 189 -2 40 194 2 air')


def run(bench):
    results={}
    for scene in (shared,access,choice,escape,births):
        results[scene.__name__]=scene(bench)
        clear(bench)
    return results
