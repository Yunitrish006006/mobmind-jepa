"""Fabric 26.4 native behavior regression in a new, loopback-only world."""
from needs_test import begin,batch,c,actor,step,set_body
import re
failures=[]
def check(ok,name,state=None):
    print('PASS' if ok else 'FAIL',name)
    if not ok: failures.append((name,state))

def summon(kind,tag,x,z=0,nbt=''):
    return f'summon {kind} {x+.5} 190 {z+.5} {{Tags:["{tag}","scene"],PersistenceRequired:1b,{nbt}}}'

def clear():
    batch('kill @e[tag=scene]','kill @e[type=item,y=190,dy=8,x=-14,dx=28,z=-14,dz=28]',
          'fill -11 190 -11 11 195 11 air','fill -11 189 -11 11 189 11 stone')
    step(22)

def test():
    batch('jepa rebirth chance 0','time set midnight','fill -14 189 -14 14 189 14 stone',
          'fill -13 190 -13 13 195 13 glass hollow','fill -12 190 -12 12 194 12 air',
          'execute positioned 0.5 190 0.5 run jepa spawn cow','tag @e[tag=jepa_nano] add probe')
    for _ in range(40):
        step(70)
        if int(actor('probe')['decisions'])>0:break
    else: raise AssertionError('arena never ticked')
    batch('jepa clear','tick freeze','fill -12 189 -12 12 189 12 stone')
    batch(summon('cow','adult',6),set_body('adult',0,100),summon('cow','calf',0,nbt='Age:-20000'))
    step(6)
    child=actor('calf')
    check(child['goal']=='follow_parent' and child['driver']=='native','calf follows adult',child)
    step(50)
    child=actor('calf')
    check(int(child['skill_ticks'])>5 and child['driver']=='jepa','parent goal finishes and releases',child)
    clear()
    batch(summon('cow','left',0,nbt='InLove:500'),summon('cow','right',2,nbt='InLove:500'))
    step(10)
    pair=actor('left')
    check(pair['goal']=='breed','native breeding goal',pair)
    step(100)
    result=batch('execute as @e[type=cow,x=-11,y=189,z=-11,dx=22,dy=6,dz=22,tag=!scene] run jepa inspect')
    check(sum('baby=true' in line for line in result)==1,'exactly one native calf joins FULL')
    batch('kill @e[type=cow,x=-11,y=189,z=-11,dx=22,dy=6,dz=22]')
    clear()
    # A living stand supplies a real, resolvable owner UUID without a player login.
    batch(summon('armor_stand','owner',11),summon('wolf','pet',0,nbt='Sitting:1b'),
          'data modify entity @e[tag=pet,limit=1] Owner set from entity @e[tag=owner,limit=1] UUID',
          summon('cow','nearby',0,1),set_body('pet',100,0))
    step(18)
    pet=actor('pet')
    check(pet['tamed']=='true' and pet['goal']=='sit' and pet['sitting']=='true' and pet['hits']=='0','sit and suppress pet hunting',pet)
    batch('data merge entity @e[tag=pet,limit=1] {Sitting:0b}')
    step(10)
    pet=actor('pet')
    check(pet['goal']=='follow_owner' and pet['sitting']=='false','follow owner',pet)
    batch('jepa mode test')
    check(actor('pet') is None,'release to vanilla')
    batch('jepa mode full')
    check(actor('pet')['lineage']==pet['lineage'],'return to FULL')
    clear()
    batch('fill -4 191 -4 4 191 4 stone',summon('bat','bat',0,nbt='NoGravity:1b'),set_body('bat',0,95))
    step(20)
    bat=actor('bat')
    check(bat['goal']=='roost' and bat['hanging']=='true' and float(bat['fatigue'])<95,'roost and recover',bat)
    batch('fill -4 191 -4 4 191 4 air')
    step(12)
    bat=actor('bat')
    check(bat['hanging']=='false' and bat['driver']=='jepa','wake after roof removal',bat)
    clear()
    batch('fill -4 190 -4 4 192 4 water',summon('slime','wet',0))
    step(8)
    wet=actor('wet')
    check(wet['goal']=='swim' and wet['driver']=='native','slime swimming',wet)
    clear()
    for kind in ['zombie','slime']:
        batch(summon('iron_golem','dummy',0,4,'NoAI:1b'),
              summon(kind,'foe',0,0,'Size:2' if kind=='slime' else 'CanBreakDoors:1b'))
        for _ in range(12):
            step(30)
            mob=actor('foe')
            if mob['goal']=='combat':break
        check(mob['goal']=='combat' and mob['target']!='none',kind+' targets golem',mob)
        step(90)
        mob=actor('foe')
        check(int(mob['hits'])>0,kind+' reports native hits',mob)
        lines=batch('data get entity @e[tag=dummy,limit=1] Health')
        check(any(re.search(r'entity data: (?!100\.0f)\d+\.\d+f',s) for s in lines),kind+' deals native damage',lines)
        clear()
        batch('kill @e[type=slime,x=-11,y=189,z=-11,dx=22,dy=6,dz=22]')
        step(24)
    batch(summon('sheep','food',0,3,'NoAI:1b'),summon('wolf','wild',0),set_body('wild',100,0))
    for _ in range(14):
        step(20)
        wild=actor('wild')
        if int(wild['bites'])>0:break
    check(int(wild['bites'])>0 and float(wild['hunger'])<80,'wild wolf feeds from native sheep hunt',wild)
    clear()
    # Negative section and inclusive 3D radius. Use fresh villagers so each
    # observation starts without memories, tickets or a previous POI result.
    batch('time set noon','setblock -32 190 0 composter')
    step(5)
    for x,z,expected in ((1,0,False),(0,1,False),(0,0,True)):
        batch(summon('villager','boundary',x,z),set_body('boundary',0,0))
        step(2)
        v=actor('boundary')
        check((v['goal']=='village')==expected and int(v['decisions'])>0,
              f'village POI at offset ({32+x},0,{z})',v)
        clear()
    batch('setblock -32 190 0 air')
    step(5)
    batch(summon('villager','removed',0),set_body('removed',0,0))
    step(2)
    v=actor('removed')
    check(v['goal']!='village' and int(v['decisions'])>0,'removed POI',v)
    clear()
    batch('time set noon','setblock 2 190 0 composter',
          'setblock -2 190 0 red_bed[part=foot,facing=north]',
          'setblock -2 190 -1 red_bed[part=head,facing=north]',summon('villager','worker',0))
    step(550)
    worker=actor('worker')
    check(worker['job']=='true' and worker['driver']=='native' and worker['activity']=='work','villager job site',worker)
    batch('time set midnight')
    step(700)
    worker=actor('worker')
    check(worker['bed']=='true' and worker['sleeping']=='true','villager sleeps',worker)
    batch('time set noon')
    step(250)
    worker=actor('worker')
    check(worker['sleeping']=='false','villager wakes',worker)
    batch('jepa rebirth chance 30','tick unfreeze')
    assert not failures,failures
    print('PASS native skills')
if __name__=='__main__':
    begin()
    try:test()
    finally:c.stop()
