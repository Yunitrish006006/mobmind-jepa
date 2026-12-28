"""Boundary signs, controller detach, explicit removals and real deaths in one world."""
from region_check import regions,delta
from ecology_population import require


def run(bench):
    def read():
        return [regions(bench,('pig',),[(x,-1)])['pig'] for x in (-1,0)]

    bench.query('fill -5 189 -6 5 194 -1 stone hollow')
    start=read()
    bench.query('execute positioned -1.5 190 -2.5 run jepa spawn pig',
                'summon pig -2.5 190 -2.5 {Tags:["still"],NoAI:1b,PersistenceRequired:1b}',
                'summon pig -3.5 190 -2.5 {Tags:["ordinary"],PersistenceRequired:1b}')
    made=read()
    delta(start[0],made[0],live=3,spawn=3)
    bench.query('jepa mode test')
    require(read()==made,'disabling a controller must not remove its living subject')
    bench.query('jepa mode full')
    require(read()==made,'rejoining a controller is not a spawn')
    bench.query('tp @e[tag=still] 0.5 190 -2.5')
    crossed=read()
    delta(made[0],crossed[0],live=-1,migration_out=1)
    delta(made[1],crossed[1],live=1,migration_in=1)
    bench.query('jepa clear')
    cleared=read()
    delta(crossed[0],cleared[0],live=-1,removed=1)
    bench.query('kill @e[tag=still]','kill @e[tag=ordinary]')
    bench.sprint(30)
    end=read()
    for i in range(2):
        delta(cleared[i],end[i],live=-1,death=1)
    return dict(start=start,spawned=made,crossed=crossed,removed=cleared,end=end)
