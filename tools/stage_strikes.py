"""Compare managed hunts with scheduled doHurtTarget calls in matched pens."""
from collections import defaultdict
import json
import subprocess
import zipfile

from ecology_population import digest, fields, require, scale

PROBE = scale.ROOT/'tests/DamageProbe.java'
# Unarmed adults, unarmored prey. Pin both vanilla attributes so a shared
# change to the control and managed groups cannot silently pass the comparison.
# Hunter, prey, starting health, attack damage
PAIRS = (
    ('wolf', 'cow', 10, 4), ('wolf', 'sheep', 8, 4), ('wolf', 'rabbit', 3, 4),
    ('fox', 'chicken', 4, 2), ('fox', 'rabbit', 3, 2), ('cat', 'rabbit', 3, 3),
    ('ocelot', 'chicken', 4, 3), ('polar_bear', 'salmon', 3, 6),
    ('axolotl', 'cod', 3, 2), ('axolotl', 'salmon', 3, 2), ('frog', 'slime', 1, 10),
)


def prepare(lab):
    subprocess.run([scale.ROOT/'tools/jdk/bin/javac', '-proc:none', '-cp',
                    str(lab/'mods/nano.jar')+':build/cp/*:server/libraries/net/fabricmc/fabric-loader/0.20.1/*',
                    '-d', lab, PROBE], check=True, cwd=scale.ROOT)
    with zipfile.ZipFile(lab/'mods/probe.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(schemaVersion=1, id='damage_probe', version='1.0.0',
                     environment='server', entrypoints=dict(server=['nano.DamageProbe']))))
        jar.write(lab/'nano/DamageProbe.class', 'nano/DamageProbe.class')


def pens():
    for i, (hunter, prey, _, _) in enumerate(PAIRS):
        x, z = -39 + i % 6 * 15, -7 if i < 6 else 7
        for y, group in ((181, 'control'), (201, 'managed')):
            yield f'fill {x-2} {y-1} {z-2} {x+3} {y+3} {z+2} stone hollow'
            if hunter == 'axolotl':
                yield f'fill {x-1} {y} {z-1} {x+2} {y+2} {z+1} water'
            elif hunter == 'polar_bear':
                yield f'setblock {x+1} {y} {z} water'
            duel = f'duel_{group}_{hunter}_{prey}'
            base = 'Age:0,OnGround:1b,PersistenceRequired:1b,'
            if group == 'control':
                base += 'NoAI:1b,'
            size = 'Size:0,' if prey == 'slime' else ''
            yield (f'summon {prey} {x+1.5} {y} {z+.5} '
                   f'{{{base}{size}UUID:[I;12,{i},{y},1],Tags:["quarry","{duel}"]}}')
            yield (f'summon {hunter} {x+.5} {y} {z+.5} '
                   f'{{{base}UUID:[I;12,{i},{y},2],Rotation:[-90f,0f],Tags:["{group}","{duel}"]}}')


def check(tag, events, driver, hp, attack):
    expected = list(range(hp, 0, -attack))
    require(len(events) == 2*len(expected), (tag, 'expected hits', len(expected), events))
    ticks = []
    for before, hit, outcome in zip(expected, events[::2], events[1::2], strict=True):
        after = max(0, before-attack)
        require(hit['event'] == 'before' and hit['driver'] == driver
                and hit['goal'] == ('none' if driver == 'vanilla' else 'PURSUE')
                and float(hit['hp']) == before and float(hit['max']) == hp
                and float(hit['attack']) == float(hit['amount']) == attack,
                (tag, 'expected hp, attack, driver', before, attack, driver, hit))
        require(outcome['tick'] == hit['tick'] and float(outcome['hp']) == after
                and outcome['event'] == ('died' if after == 0 else 'survived'),
                (tag, 'expected hp after', after, hit, outcome))
        ticks.append(int(hit['tick']))
    gaps = [b-a for a, b in zip(ticks, ticks[1:])]
    # A frozen sprint may overshoot slightly. A hunter can also lose contact
    # after knockback, so only the scheduled control has an upper bound here.
    require(all(gap >= 20 and (driver != 'vanilla' or gap <= 22) for gap in gaps),
            (tag, 'hit intervals', gaps))
    return gaps


def run(bench):
    bench.query('difficulty normal', 'jepa mode test')
    bench.query(*pens())
    control = 'execute as @e[tag=control] run controlhit'
    bench.query(control, 'jepa mode full', 'execute as @e[tag=managed] run jepa needs 90 0',
                'execute as @e[tag=quarry,nbt=!{NoAI:1b}] run jepa needs 0 0')
    # The longest control (wolf vs cow) needs three hits. No command makes
    # the managed group attack. Both groups run in the same frozen sprints.
    for _ in range(2):
        bench.sprint(20)
        bench.query(control)
    bench.sprint(80)
    records = defaultdict(list)
    for line in bench.query('strikereport'):
        if line.startswith('strike='):
            row = fields(line)
            records[row.pop('strike')].append(row)
    results = {}
    for hunter, prey, hp, attack in PAIRS:
        pair = f'{hunter}_{prey}'
        item = {}
        for group, driver in [('control', 'vanilla'), ('managed', 'jepa' if hunter == 'wolf' else 'ecology')]:
            tag = f'duel_{group}_{pair}'
            item[group+'_gaps'] = check(tag, records.pop(tag, []), driver, hp, attack)
        row, = [fields(line) for line in bench.query(
            f'execute as @e[tag=managed,tag=duel_managed_{pair}] run jepa inspect') if line.startswith('id=')]
        gaps = item['managed_gaps']
        require(row['hit_role']=='hunt' and row['hit_target']==prey and row['kills']=='1'
                and int(row['hits'])==len(gaps)+1 and int(row['hit_interval'])==(gaps[-1] if gaps else -1)
                and float(row['hit_hp_before'])==hp-len(gaps)*attack and float(row['hit_hp_after'])==0, row)
        results[pair] = dict(driver=driver, hp=hp, damage=attack, hits=len(gaps)+1,
                             died=True, **item)
    require(not records, ('unexpected trial', records))
    mortality, = [line for line in bench.query('jepa ecology deaths') if line.startswith('last_death=')]
    require(f'causes=mob={len(PAIRS)}' in mortality, mortality)
    roles={}
    for x,tag,role in [(-20,'targeted','hunt'),(0,'incidental','combat'),(20,'provoked','retaliate')]:
        bench.query(f'fill {x-2} 219 -2 {x+2} 224 2 stone hollow',
                    f'summon cat {x}.0 220 0.5 {{Tags:["trialcat","{tag}"]}}',
                    f'summon rabbit {x+1}.0 220 0.5 {{Tags:["trialrabbit"]}}',
                    f'execute as @e[tag={tag}] run jepa needs 90 0',
                    f'execute as @e[tag={tag}] run catimpact')
        row, = [fields(line) for line in bench.query(f'execute as @e[tag={tag}] run jepa inspect')
                if line.startswith('id=')]
        roles[tag]={k:row[k] for k in ('hits','bites','kills','hit_role','consumed','last_meal')}
        require(row['hit_role']==role and row['hits']==row['kills']=='1'
                and int(row['bites'])==int(role=='hunt') and int(row['consumed'])==(3000 if role=='hunt' else 0)
                and row['last_meal']==('prey' if role=='hunt' else 'none'),roles)
    return dict(probe_sha256=digest(PROBE), pairs=results, mortality=mortality, native_cat=roles)
