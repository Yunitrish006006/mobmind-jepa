"""One paid meal per isolated pen, depleted choices and saved digestion deadlines."""
from ecology_population import fields, require
from stage_grass import spawn
from stage_flight import condition, totals


DURATIONS={'cow':600, 'pig':400, 'cod':240, 'parrot':160}


def read(bench, tag):
    row, = [fields(r) for r in bench.query(f'execute as @e[tag={tag}] run jepa inspect') if r.startswith('id=')]
    return {k:int(row[k]) for k in ('nutrition','consumed','chews','digested','digest_at','digest_ticks')}


def run(bench):
    bench.query('gamerule minecraft:mob_griefing true')
    for x,kind,food in [(-36,'cow','grass_block'),(-24,'pig','farmland'),(-12,'cod','stone'),
                        (0,'parrot','stone'),(12,'sheep','stone')]:
        bench.query(f'fill {x-1} 189 -1 {x+1} 194 1 stone hollow',f'setblock {x} 189 0 {food}')
        if kind=='pig':
            bench.query(f'setblock {x} 190 0 carrots[age=7]')
        if kind=='cod':
            bench.query(f'fill {x} 190 0 {x} 192 0 water')
        if kind=='parrot':
            bench.query('summon item 0.5 190 0.5 {Item:{id:"minecraft:wheat_seeds",count:1}}')
        bench.query(spawn(kind,x,kind),f'execute as @e[tag={kind}] run jepa needs 90 0')
    start=bench.game_time()
    bench.sprint(32)
    first={kind:read(bench,kind) for kind in DURATIONS}
    for kind,duration in DURATIONS.items():
        mob=first[kind]
        require(start < mob['digest_at']-duration <= bench.game_time()
                and 0<mob['nutrition']==mob['consumed'] and 1<=mob['chews']<=2, (kind,mob))
    require(not any(read(bench,'sheep').values()), 'unpaid chewing')
    # A second meal does not postpone digestion. The only initial plant
    # depletes, then a fresh alternative item must cover the remaining hunger.
    bench.query('execute as @e[tag=pig] run jepa needs 100 0',
                'summon item -23.5 190 0.5 {PickupDelay:42s,Item:{id:"minecraft:potato",count:1}}')
    bench.sprint(60)
    final={kind:read(bench,kind) for kind in DURATIONS}
    require(condition(bench,'if block -24 190 0 carrots[age=0] unless entity @e[type=item]'),final)
    require(final['pig']['consumed']==15000,final)
    for kind,row in final.items():
        require(row['digest_at']==first[kind]['digest_at'] and row['digested']==0 and
                0<row['chews']<=5 and row['nutrition']==min(12000,row['consumed']),row)
    require(totals(bench)['food_used']==sum(m['consumed'] for m in final.values()),final)
    bench.query('execute as @e[type=!item,type=!player] run jepa needs 0 0')
    return dict(first=first,final=final)


def verify_restart(bench, original):
    def snapshot():
        return {kind:read(bench,kind) for kind in DURATIONS}
    saved=snapshot()
    for kind,row in saved.items():
        require(row['digest_at']==original['final'][kind]['digest_at'] and row['digest_ticks']>0
                and row['nutrition']==original['final'][kind]['nutrition'],row)
    # Different body clocks expire in order. Suspend the cow over water.
    bench.query('setblock -36 190 0 water')
    results={}
    for kind in ('parrot','cod','pig','cow'):
        bench.sprint(saved[kind]['digest_at']+10-bench.game_time())
        now=snapshot()
        for name,row in now.items():
            done=name!='cow' and bench.game_time()>=saved[name]['digest_at']
            require(row['digested']==int(done) and (row['digest_at']==0)==done, (kind,name,row))
        results[kind]=now[kind]
    bench.query('setblock -36 190 0 air')
    bench.sprint(130)
    final=snapshot()
    require(all(m['digested']==1 and m['digest_at']==m['chews']==m['consumed']==0 for m in final.values()),final)
    require(condition(bench,'unless entity @e[type=item]') and totals(bench)['food_used']==0,final)
    return dict(reloaded=saved,at_deadline=results,final=final)
