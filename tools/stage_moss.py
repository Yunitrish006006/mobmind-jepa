"""Slime grazing. Isolate hunger, terrain permission and competing grazers."""
from ecology_population import require
from stage_grass import inspect, spawn, stock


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
    return dict(partial=partial,normal=normal,pale=pale,shared=shared,protected=protected,
                interrupted=changed,full=amounts('full'))
