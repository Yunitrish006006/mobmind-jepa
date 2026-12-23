"""Integration checks for living cow attachments in a disposable loopback world."""
from needs_test import actor, batch, c, lab, set_body, spawn, step


def begin():
    c.launch(7108, 25571)
    batch('gamerule minecraft:spawn_mobs false', 'forceload add -16 -16 15 15', 'tick freeze')
    for _ in range(40):
        step(100)
        if any('ready_area' in line for line in batch(
                'execute if loaded -9 190 -9 if loaded 9 190 9 run say ready_area')):
            break
    else:
        raise AssertionError('area not loaded')
    step(150)


def learn():
    batch('kill @e[type=!player]', 'jepa rebirth chance 0',
          'fill -10 189 -10 10 189 10 stone', 'fill -10 190 -10 10 194 10 glass hollow',
          'fill -9 190 -9 9 193 9 air', 'fill -1 189 -1 1 189 1 grass_block',
          spawn('saved'), set_body('saved', 100, 0))
    # No memory key in the old settings file.
    assert actor('saved')['memory_mode'] == 'off'
    batch('jepa memory adaptive', 'jepa performance workers 1')
    step(45)
    state = actor('saved')
    assert state['places'] == state['learned_meals'] == '1', state
    assert float(state['hunger']) < 100 and int(state['eat_ticks']) > 0
    batch('jepa memory off')
    assert actor('saved')['places'] == '0'
    batch('jepa memory adaptive', 'jepa mode test', 'jepa mode full')
    assert actor('saved')['places'] == '1'
    batch('fill -1 189 -1 1 189 1 stone', set_body('saved', 100, 0))
    step(35)
    empty = actor('saved')
    assert int(empty['misses']) == 1 and empty['places'] == '0', empty
    assert empty['eat_ticks'] == '0' and empty['hunger'] == '100.0', empty
    batch('damage @e[tag=saved,limit=1] 1 minecraft:generic')
    step(5)
    hurt = actor('saved')
    assert hurt['goal'] == 'flee' and hurt['places'] == hurt['learned_hurts'] == '1', hurt
    batch(spawn('other', x=6), spawn('control', kind='villager', x=-6))
    assert actor('other')['places'] == '0'
    assert actor('control')['memory_mode'] == 'off'
    batch('jepa collect start', 'jepa memory off', 'jepa collect stop')
    assert actor('saved')['memory_mode'] == 'adaptive'
    # Same X/Z in two dimensions must not resolve to the same food.
    batch('fill 5 189 -1 7 189 1 grass_block', 'tp @e[tag=other] 6.5 190 0.5',
          set_body('other', 100, 0))
    step(45)
    assert actor('other')['places'] == '1'
    batch('execute in minecraft:the_nether run forceload add 0 -16 15 15')
    step(180)
    batch('execute in minecraft:the_nether run fill 0 189 -10 10 189 10 stone',
          'execute in minecraft:the_nether run tp @e[tag=other,limit=1] 6.5 190 -7.5 180 0',
          set_body('other', 100, 0))
    step(8)
    foreign = actor('other')
    assert any('foreign_ok' in line for line in batch('execute as @e[tag=other] at @s if dimension minecraft:the_nether run say foreign_ok'))
    assert foreign and foreign['recall'] == 'none' and foreign['goal'] == 'search', foreign
    batch('execute in minecraft:overworld run tp @e[tag=other,limit=1] 6.5 190 -7.5 180 0',
          set_body('other', 100, 0))
    step(8)
    home = actor('other')
    assert home and home['lineage'] == foreign['lineage'] and home['recall'] == 'food', home
    # Stop both cows from learning additional grass blocks during reload warmup.
    batch(set_body('saved', 0, 100), set_body('other', 0, 100),
          'execute in minecraft:the_nether run forceload remove all', 'save-all flush')
    batch('forceload remove all')
    for _ in range(12):
        step(100)
        if actor('saved') is None and actor('other') is None:
            break
    else:
        raise AssertionError('test subjects were not unloaded')
    batch('forceload add -16 -16 15 15')
    for _ in range(20):
        step(50)
        if actor('saved') and actor('other'):
            break
    assert actor('saved')['lineage'] == hurt['lineage'] and actor('saved')['places'] == '1'
    assert actor('other')['lineage'] == home['lineage'] and actor('other')['places'] == '1'
    print('PASS dimension isolation, recall on return and chunk reload')
    return hurt['lineage'], home['lineage']


def restart(lineage, other_lineage):
    state = actor('saved')
    assert state['lineage'] == lineage and state['memory_mode'] == 'adaptive', state
    assert state['places'] == '1', state
    other = actor('other')
    assert other['lineage'] == other_lineage and other['places'] == '1', other
    batch('jepa rebirth chance 100', 'kill @e[tag=saved]', spawn('next', x=3))
    child = actor('next')
    assert child['life'] == '2' and child['lineage'] == lineage, child
    assert child['places'] == '0' and child['hunger'] == '0.0', child
    print('PASS old settings, meal, empty visit, emergency, isolation, recording guard, restart and rebirth')


def check_rescan():
    # Probe one decision after a real meal goes missing. Keep the new patch
    # out of reach and beyond the ordinary 30-degree downward rays.
    batch('jepa rebirth chance 0', 'jepa performance full', 'jepa performance workers 0',
          'gamerule minecraft:spawn_mobs false')
    for case in ('open', 'wall', 'body', 'wolf', 'places', 'threshold', 'hidden', 'visible'):
        batch('kill @e[type=!player]', 'fill -9 189 -9 9 189 9 stone',
              'fill -9 190 -9 9 193 9 air',
              'jepa memory ' + ('places' if case == 'places' else 'adaptive'))
        step(25)
        # Items from the previous cow can occlude the remembered surface.
        batch('kill @e[type=item]', 'fill -1 189 -1 1 189 1 grass_block', spawn('forager'), set_body('forager', 100, 0))
        # 42 actual ticks align with the fifth decision before an urgent rescan.
        step(41)
        meal = actor('forager')
        assert int(meal['eat_ticks']) > 0 and meal['places'] == '1', meal
        if case == 'threshold':
            # Keep the same patch underfoot as hunger rises through 45%.
            batch('fill -1 190 -1 1 192 1 glass hollow', 'setblock 0 190 0 air',
                  set_body('forager', 0, 100))
            step(50)
            rested = actor('forager')
            batch(set_body('forager', 44, 0))
            step(100)
            fed = actor('forager')
            assert int(fed['eat_ticks']) > int(rested['eat_ticks']), fed
            assert fed['misses'] == fed['rescan_rays'] == '0', fed
            print('PASS skipped food scan at hunger threshold')
            continue
        batch('fill -1 189 -1 1 189 1 stone', set_body('forager', 100, 0))
        if case in ('hidden', 'visible'):
            batch('tp @e[tag=forager] 0.5 190 -3.0 0 0',
                  'data merge entity @e[tag=forager,limit=1] {Motion:[0d,0d,0d],OnGround:1b}')
            if case == 'hidden':
                batch('fill -4 190 -2 4 193 -2 stone')
            step(9)
            approach = actor('forager')
            assert approach['recall'] == 'food' and approach['misses'] == '0', approach
            batch('tp @e[tag=forager] 0.5 190 -2.7 0 0',
                  'data merge entity @e[tag=forager,limit=1] {Motion:[0d,0d,0d],OnGround:1b}')
            step(9)
            checked = actor('forager')
            assert checked['misses'] == ('0' if case == 'hidden' else '1'), checked
            assert checked['places'] == ('1' if case == 'hidden' else '0'), checked
            assert any('outside_ok' in line for line in batch(
                'execute if entity @e[tag=forager,x=0.5,y=190,z=0.5,distance=1.51..] run say outside_ok'))
            print('PASS approach check', case)
            continue
        for _ in range(8):
            step(1)
            miss = actor('forager')
            if miss['misses'] == '1':
                break
        assert miss['misses'] == '1' and miss['rescan_rays'] == '0', miss
        batch('tp @e[tag=forager] 0.5 190 0.5 0 0',
              'data merge entity @e[tag=forager,limit=1] {Motion:[0d,0d,0d],OnGround:1b}',
              'fill -1 189 5 1 189 7 grass_block')
        if case == 'wall':
            batch('fill -4 190 3 4 193 3 stone')
        if case in ('wolf', 'body'):
            kind = 'wolf' if case == 'wolf' else 'sheep'
            batch(f'summon {kind} 0.5 190 3.5 {{NoAI:1b,Tags:["screen"]}}')
            assert any('screen_ready' in line for line in batch(
                'execute if entity @e[tag=screen] run say screen_ready'))
        for _ in range(8):
            step(1)
            state = actor('forager')
            if state['decisions'] != miss['decisions']:
                break
        assert int(state['decisions']) == int(miss['decisions']) + 1, state
        if case == 'wolf':
            assert state['seen'] == 'wolf', state
        rays = 0 if case in ('wolf', 'places') else 5
        assert int(state['rescan_rays']) == rays, state
        assert int(state['rescan_hits']) == int(case == 'open'), state
        assert state['food_seen'] == ('true' if case == 'open' else 'false'), state
        assert state['goal'] == {'wolf': 'flee', 'open': 'forage'}.get(case, 'search'), state
        assert state['eat_ticks'] == miss['eat_ticks'], state
        if case == 'open':
            batch('fill -4 190 3 4 193 3 stone')
            step(9)
            blocked = actor('forager')
            assert blocked['food_seen'] == 'false' and blocked['goal'] == 'search', blocked
        step(25)
        assert int(actor('forager')['rescan_rays']) == rays
        print('PASS empty patch rescan', case)


def check_grazing():
    # Start with a real, visible FORAGE target. Reposition to a controlled
    # distance to isolate the downward glance from navigation variability.
    batch('jepa memory adaptive', 'jepa performance full', 'jepa performance workers 0',
          'jepa rebirth chance 0', 'gamerule minecraft:spawn_mobs false')
    for case in ('open', 'removed', 'wall', 'water', 'body', 'hurt', 'late_removal', 'plant'):
        batch('kill @e[type=!player]', 'fill -9 189 -9 9 189 9 stone', 'fill -9 190 -9 9 193 9 air')
        step(25)
        batch('kill @e[type=item]', 'setblock 0 189 2 grass_block')
        if case == 'plant':
            batch('setblock 0 189 2 dirt', 'setblock 0 190 2 short_grass')
        batch(spawn('grazer'), set_body('grazer', 100, 0))
        step(2)
        target = actor('grazer')
        assert target['goal'] == 'forage' and target['food_seen'] == 'true', target
        batch('tp @e[tag=grazer] 0.5 190 1.25 0 0',
              'data merge entity @e[tag=grazer,limit=1] {Motion:[0d,0d,0d],OnGround:1b}')
        if case in ('removed', 'wall', 'water', 'body', 'hurt'):
            batch(dict(removed='setblock 0 189 2 stone', wall='setblock 0 190 2 stone',
                       water='setblock 0 190 2 water',
                       body='summon sheep 0.5 190 2.25 {NoAI:1b,PersistenceRequired:1b}',
                       hurt='damage @e[tag=grazer,limit=1] 1 minecraft:generic')[case])
        step(2)
        check = actor('grazer')
        assert int(check['decisions']) > int(target['decisions']), (case, check)
        assert check['eat_ticks'] == '0' and check['hunger'] == '100.0', (case, check)
        if case in ('open', 'late_removal', 'plant'):
            assert check['goal'] == 'eat' and check['food_seen'] == 'true', check
            if case == 'late_removal':
                batch('setblock 0 189 2 stone')
            step(10)
            after = actor('grazer')
            assert (int(after['eat_ticks']) > 0) == (case != 'late_removal'), (case, after)
            assert (float(after['hunger']) < 100) == (case != 'late_removal'), (case, after)
        elif case == 'hurt':
            assert check['goal'] == 'flee', check
        else:
            assert check['goal'] != 'eat' and check['food_seen'] == 'false', (case, check)
        print('PASS close food confirmation', case)


if __name__ == '__main__':
    begin()
    try:
        lineage = learn()
    finally:
        c.stop()
    (lab/'7108.log').rename(lab/'before.log')
    begin()
    try:
        restart(*lineage)
        check_rescan()
        check_grazing()
    finally:
        c.stop()
