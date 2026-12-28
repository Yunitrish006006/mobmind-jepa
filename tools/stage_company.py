"""Single-hop sheep warnings and a separate feeding-companion trial."""
from ecology_population import fields, require
from stage_flight import condition
from stage_grass import spawn


def sheep(tag, uid, x, z=0):
    return spawn('sheep', x, tag, f'UUID:[I;107,7,1,{uid}],Rotation:[-90f,0f],', z)


def read(bench, tag):
    row, = [fields(line) for line in bench.query(f'execute as @e[tag={tag}] run jepa inspect')
            if line.startswith('id=')]
    require(row['species'] == 'sheep' and int(row['damage']) == 0, (tag, row))
    keys = 'id goal seen consumed company_strength company_scans company_alerts company_id company_moves company_meals'
    return {key: row[key] for key in keys.split()}


def bond(bench, tags):
    # Rest together on a bare stone floor. At the ends of each chain only
    # the adjacent sheep is within three blocks, so its identity is known.
    bench.query(*(f'execute as @e[tag={tag}] run jepa needs 0 100' for tag in tags))
    bench.sprint(80)
    strengths = {}
    for tag in tags:
        row = read(bench, tag)
        strengths[tag] = int(row['company_strength'])
        require(strengths[tag] >= 3 and int(row['company_scans']) >= 3
                and row['company_alerts'] == row['consumed'] == '0', (tag, row))
    return strengths


def alarm(bench):
    tags = ('watch', 'listener', 'third', 'screened')
    bench.query('fill -10 189 -5 15 194 8 stone hollow',
                sheep('watch', 1, 0), sheep('listener', 2, 2),
                sheep('third', 3, 4), sheep('screened', 4, 0, 2.5))
    strengths = bond(bench, tags)

    # Along x, wolf --6-- watch --4.5-- listener --5-- third.
    # The wall hides a trusted sheep 5.5 blocks from watch. The stranger
    # has line of sight but never gets close enough to build trust.
    positions = dict(watch=(.5, .5), listener=(5, .5), third=(10, .5),
                     screened=(.5, 6), stranger=(4.5, -2.5))
    bench.query(sheep('stranger', 5, 4, -3),
                *(f'tp @e[tag={tag}] {x} 190 {z} -90 0' for tag, (x, z) in positions.items()),
                'fill -3 190 3 3 193 3 stone',
                'execute as @e[type=sheep] run attribute @s minecraft:movement_speed base set 0',
                'execute as @e[type=sheep] run jepa needs 0 0',
                spawn('wolf', -6, 'danger', 'NoAI:1b,UUID:[I;107,7,1,6],'))
    start = bench.game_time()
    for _ in range(5):
        bench.sprint(5)
        listener = read(bench, 'listener')
        if int(listener['company_alerts']) > 0:
            break
    delay = bench.game_time() - start
    watch = read(bench, 'watch')
    require(watch['seen'] == 'wolf' and watch['goal'] == 'flee'
            and watch['company_id'] == '-1', watch)
    require(listener['seen'] != 'wolf' and listener['goal'] == 'flee'
            and listener['company_id'] == watch['id'] and int(listener['company_alerts']) > 0,
            (watch, listener))
    # Hold the geometry for two more decisions. A relay would now reach third.
    controls = ('third', 'screened', 'stranger')
    scans = {tag: int(read(bench, tag)['company_scans']) for tag in controls}
    bench.sprint(21)
    for tag, (x, z) in positions.items():
        require(condition(bench, f'positioned {x} 190 {z} if entity @e[tag={tag},distance=..0.2]'), tag)
    checks = {tag: read(bench, tag) for tag in controls}
    for tag, row in checks.items():
        require(int(row['company_scans']) > scans[tag] and row['company_alerts'] == '0'
                and row['company_id'] == '-1' and row['goal'] != 'flee' and row['seen'] != 'wolf',
                (tag, row))
    require(int(checks['stranger']['company_strength']) < 3, checks)
    bench.query('attribute @e[tag=listener,limit=1] minecraft:movement_speed base set 0.23')
    bench.sprint(10)
    # A sheep still at x=5 cannot intersect this box starting at x=6.
    require(condition(bench, 'if entity @e[tag=listener,x=6,y=190,z=-4,dx=8,dy=2,dz=9]'),
            ('did not move away from wolf', read(bench, 'listener')))
    bench.query('tp @e[tag=danger] -8.5 190 -3.5',
                'fill -7 190 -4 -7 193 7 stone',
                'tp @e[tag=listener] 5 190 0.5 -90 0',
                'attribute @e[tag=listener,limit=1] minecraft:movement_speed base set 0')
    bench.sprint(45)
    expired = read(bench, 'listener')
    require(expired['company_id'] == '-1' and expired['goal'] != 'flee', expired)
    return dict(strengths=strengths, detected_by_tick=delay, watch=watch, listener=listener,
                controls=checks, moved_away=True, after_expiry=expired['goal'])


def meal(bench):
    bench.query('fill 19 189 -3 35 194 3 stone hollow',
                sheep('eater', 7, 30), sheep('seeker', 8, 28))
    strengths = bond(bench, ('eater', 'seeker'))
    # One grass block seven blocks away is outside Harvest.find. After
    # approaching the eater the seeker must still find and debit it itself.
    bench.query('setblock 30 189 0 grass_block',
                'tp @e[tag=eater] 30.5 190 0.5 -90 0',
                'tp @e[tag=seeker] 23.5 190 0.5 -90 0',
                'execute as @e[tag=eater] run jepa needs 90 0',
                'execute as @e[tag=seeker] run jepa needs 90 0')
    for _ in range(12):
        bench.sprint(10)
        seeker = read(bench, 'seeker')
        if int(seeker['consumed']) > 0:
            break
    eater = read(bench, 'eater')
    require(int(seeker['company_meals']) > 0 and int(seeker['consumed']) > 0
            and int(eater['consumed']) > 0, (eater, seeker))
    require(condition(bench, 'positioned 30.5 189.5 0.5 if entity @e[tag=seeker,distance=..2]'), seeker)
    return dict(strengths=strengths, eater=eater, seeker=seeker)


def run(bench):
    bench.query('gamerule minecraft:mob_griefing false')
    return dict(alarm=alarm(bench), meal=meal(bench))


SOCIAL="alarm"
