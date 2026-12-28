"""Slime grazing. Isolate hunger, terrain permission and competing grazers."""
from ecology_population import fields, require
from stage_grass import inspect, spawn, stock


def digestion(bench,selector):
    return [int(fields(row)['digest_at']) for row in
            bench.query(f'execute as @e[type=slime,{selector}] run jepa inspect') if row.startswith('id=')]


def run(bench):
    def block(x,kind):
        require(bench.query(f'execute if block {x} 189 0 {kind} run jepa ecology'),(x,kind))

    def pen(x,tag,kind='moss_block',count=1,need=95):
        bench.query(f'fill {x-1} 189 -1 {x+1} 194 1 stone hollow',f'setblock {x} 189 0 {kind}',
                    *(spawn('slime',x,tag,'Size:0,') for _ in range(count)),
                    f'execute as @e[tag={tag}] run jepa needs {need} 0')

    def amounts(tag):
        actors=inspect(bench,'tag='+tag)
        require(actors and all(a['consumed']==a['nutrition'] for a in actors),actors)
        return sorted(int(a['consumed']) for a in actors)

    bench.query('gamerule minecraft:mob_griefing true')
    pen(-30,'normal')
    pen(-20,'pale','pale_moss_block')
    pen(-10,'full',need=0)
    pen(0,'shared',count=2)
    pen(10,'changed')
    bench.sprint(45)
    partial,=amounts('normal')
    require(0<partial<12000 and stock(bench,-30,'slime')==12000-partial,partial)
    block(-30,'moss_block')
    block(-20,'pale_moss_block')
    changed=amounts('changed')
    bench.query('setblock 10 189 0 stone')
    bench.sprint(65)
    for x in (-30,-20,0):
        block(x,'dirt')
        require(stock(bench,x,'slime')==0,x)
    block(-10,'moss_block')
    block(10,'stone')
    require(amounts('full')==[0] and amounts('changed')==changed,changed)
    normal,pale,shared=map(amounts,('normal','pale','shared'))
    require(partial<normal[0]<=12000 and partial<pale[0]<=12000,(normal,pale))
    require(len(shared)==2 and min(shared)>0 and sum(shared)==12000,shared)
    require(not bench.query('execute if entity @e[type=item] run jepa ecology'),'unexpected drop')
    # Replacing the block immediately cannot replenish the position's debt.
    bench.query('setblock 0 189 0 moss_block')
    require(stock(bench,0,'slime')<3000,'refilled too early')
    bench.query('gamerule minecraft:mob_griefing false')
    pen(20,'protected')
    bench.sprint(110)
    block(20,'moss_block')
    protected,=amounts('protected')
    require(protected>0 and stock(bench,20,'slime')<12000,protected)
    require(amounts('shared')==shared,shared)
    due=sorted(t for t in digestion(bench,'tag=!dummy') if t)
    require(len(due)==3 and min(due)>bench.game_time(),due)
    require(digestion(bench,'tag=protected')==digestion(bench,'tag=changed')==digestion(bench,'tag=full')==[0],due)
    require(not bench.query('execute if entity @e[type=item] run jepa ecology'),'premature drop')
    return dict(due=due,partial=partial,normal=normal,pale=pale,shared=shared,protected=protected,
                interrupted=changed,full=amounts('full'))

def after(bench,saved):
    def balls():
        return len(bench.query('execute as @e[type=item,nbt={Item:{id:"minecraft:slime_ball",count:1}}] run jepa ecology'))

    due=sorted(t for t in digestion(bench,'tag=!dummy') if t)
    require(due==saved['due'] and min(due)>bench.game_time(),due)
    bench.sprint(min(due)-bench.game_time()-8)
    require(balls()==0,'early drop')
    bench.sprint(100)
    require(balls()==3 and not any(digestion(bench,'tag=!dummy')),'missing or duplicate drop')
    bench.sprint(250)
    require(balls()==3,'repeated drop')

    # A second meal must work. A large slime killed while digesting cannot
    # duplicate the pending output when vanilla creates its smaller children.
    bench.query('kill @e[type=item]','gamerule minecraft:mob_griefing true',
                'setblock -30 189 0 moss_block','execute as @e[tag=normal] run jepa needs 95 0',
                'fill 29 189 -1 32 194 2 stone hollow','fill 30 189 0 31 189 1 moss_block',
                spawn('slime',30,'divide','Size:1,'),'execute as @e[tag=divide] run jepa needs 95 0')
    bench.sprint(110)
    require(all(digestion(bench,'tag=normal')) and all(digestion(bench,'tag=divide')),'second meal')
    bench.query('gamerule minecraft:mob_drops false','kill @e[tag=divide]')
    bench.sprint(40)
    children=digestion(bench,'x=28,y=188,z=-2,dx=5,dy=8,dz=5')
    require(2<=len(children)<=4 and not any(children),children)
    bench.sprint(210)
    require(balls()==0 and digestion(bench,'tag=normal')==[0],'mob drops off')
    bench.query('gamerule minecraft:mob_drops true')
    bench.sprint(100)
    require(balls()==0,'deferred payout')
    return dict(due=due,balls=3,split_children=len(children),suppressed=True)
