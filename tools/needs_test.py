"""v0.4 survival checks on the disposable rebirth harness, with a real restart."""
from rebirth_test import begin, batch, c, actor, lab, send, wait_for, status

def step(ticks):
    send('tick sprint '+str(ticks))
    wait_for('Sprint completed')

def set_body(tag,h,f):
    return f'execute as @e[tag={tag},limit=1] run jepa needs {h} {f}'

def spawn(tag,kind='cow',x=0,z=0,yaw=0,y=190):
    return f'summon {kind} {x+.5} {y} {z+.5} {{Tags:["{tag}"],PersistenceRequired:1b,OnGround:1b,Rotation:[{yaw}f,0f]}}'

def reset():
    batch('kill @e[tag=trial]','fill -10 189 -10 10 189 10 stone',
          'fill -10 190 -10 10 193 10 air')

def test():
    # Loaded chunks can still be waiting for entity ticking on fresh worlds.
    batch('gamerule minecraft:spawn_mobs false','time set midnight','jepa rebirth chance 0','fill -13 189 -13 13 189 13 stone')
    batch('execute positioned 0.5 190 0.5 run jepa spawn cow','tag @e[tag=jepa_nano] add probe')
    for _ in range(40):
        step(100)
        if int(actor('probe')['decisions'])>0:break
    else:raise AssertionError('arena not ticking entities')
    batch('jepa clear','tick freeze')
    batch(spawn('trial'),set_body('trial',0,95),'damage @e[tag=trial,limit=1] 1 minecraft:generic')
    step(13)
    fresh=actor('trial')
    assert fresh['goal']=='flee' and fresh['damage']=='1',fresh
    print('PASS damage before first AI tick')
    for species,block in [('cow','grass_block'),('villager','hay_block'),('slime','moss_block'),('bat','oak_leaves[persistent=true]')]:
        reset()
        batch(f'fill -3 189 -3 3 189 3 {block}',spawn('trial',species),set_body('trial',95,5))
        if species=='bat':batch('setblock 0 190 1 oak_leaves[persistent=true]')
        step(45)
        state=actor('trial')
        assert state['goal']=='eat' and int(state['eat_ticks'])>0 and float(state['hunger'])<95,state
        assert any('food_ok' in msg for msg in batch(f'execute if block 0 189 0 {block} run say food_ok'))
        print('PASS food',species)
    reset()
    batch(spawn('trial'),set_body('trial',95,0),'fill -3 189 2 3 189 6 grass_block')
    step(4)
    spot=actor('trial')
    assert spot['goal']=='forage',spot
    step(60)
    meal=actor('trial')
    assert int(meal['eat_ticks'])>0 and float(meal['hunger'])<95,meal
    print('PASS seek and approach grass')
    reset()
    batch(spawn('trial'),set_body('trial',95,0),'fill -3 189 2 3 189 6 grass_block',
          'fill -3 190 1 3 193 1 stone')
    step(5)
    assert actor('trial')['goal']=='search'
    print('PASS wall occlusion')
    reset()
    batch(spawn('trial'),set_body('trial',0,100))
    step(35)
    resting=actor('trial')
    assert resting['motion']=='rest' and float(resting['fatigue'])<100 and int(resting['rest_ticks'])>0,resting
    batch('damage @e[tag=trial,limit=1] 1 minecraft:generic')
    step(12)
    hurt=actor('trial')
    assert hurt['goal']=='flee' and hurt['rest_ticks']==resting['rest_ticks'],hurt
    print('PASS rest and damage preemption')
    # A cow's horizontal ray starts 1.3 blocks up, above the 0.85-high wolf.
    # At 3 blocks on flat ground the downward ray has already hit the floor.
    # Check both original sight lines plus the extra close-range sight line.
    for distance, height in [(3,191), (1.75,190), (3,190)]:
        reset()
        step(22)
        # Test only the wolf interrupting a meal. Fatigue can otherwise win
        # the auction before the wolf appears as hunger falls during eating.
        batch('kill @e[type=item]', 'fill -3 189 -3 3 189 3 grass_block',
              spawn('trial'),set_body('trial',100,0))
        step(34)
        eating=actor('trial')
        assert eating['goal']=='eat',eating
        batch('tp @e[tag=trial,limit=1] 0.5 190 0.5 0 0',
              'data merge entity @e[tag=trial,limit=1] {Motion:[0d,0d,0d]}')
        if height==191:batch('fill -1 190 2 1 190 4 stone')
        batch(spawn('hunter','wolf',0,distance,180,height),set_body('hunter',0,100))
        # The following urgent scan can face away from the wolf already.
        # Check that escape happens without damage and persists after turning.
        step(10)
        cow=actor('trial')
        assert cow['goal']=='flee' and cow['damage']=='0' and cow['tier']=='near',cow
        tired=actor('hunter')
        assert tired['goal']=='rest' and tired['hits']=='0',tired
        print('PASS flee from visible wolf during meal, tired predator holds attack',distance,height)
        batch('kill @e[tag=hunter]')
    for hunter,prey in [('wolf','cow'),('zombie','villager')]:
        reset()
        batch(spawn('trial',hunter),spawn('prey',prey,0,1,180),set_body('trial',100,0))
        step(8)
        state=actor('trial')
        assert int(state['bites'])>0 and float(state['hunger'])<80,state
        batch('kill @e[tag=prey]')
        print('PASS prey contact',hunter)
    reset()
    batch('fill -6 189 -6 6 193 6 glass hollow',spawn('saved'),set_body('saved',67,53),'jepa mode test','jepa mode full')
    assert actor('saved')['hunger']=='67.0' and actor('saved')['fatigue']=='53.0'
    batch('jepa rebirth chance 100',spawn('old'),set_body('old',96,97),'kill @e[tag=old]')
    status('pending=1 {cow=1}')
    batch('save-all flush','tick unfreeze')
    print('PASS mode switching and save')

def after_restart():
    batch('tick freeze')
    saved=actor('saved')
    assert 67<=float(saved['hunger'])<90 and float(saved['fatigue'])>0,saved
    batch(spawn('new',x=3))
    body=actor('new')
    assert body['life']=='2' and body['hunger']==body['fatigue']=='0.0',body
    batch('jepa rebirth chance 30','tick unfreeze')
    print('PASS restart retained living body, rebirth reset hunger and fatigue')

if __name__=='__main__':
    begin()
    try:test()
    finally:c.stop()
    (lab/'3201.log').rename(lab/'before.log')
    begin()
    try:after_restart()
    finally:c.stop()
