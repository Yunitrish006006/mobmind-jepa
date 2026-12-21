"""Integration test using a disposable world, restarted once. No player connections."""
import os, re, shutil
os.environ.update(NANO_SPECIES_TEST='1',NANO_LIFE_TEST='1')
import capture as c
from capture import lab,root,send,wait_for

assert c.isolated and lab.name.startswith('rebirth-')
print('Lab',lab)
shutil.copy(root/'server/jepa/active.bin',lab/'jepa/active.bin')
shutil.copy(root/'server/jepa/settings.json',lab/'jepa/settings.json')
def batch(*cmds):
    send(*cmds,'say life_stage')
    lines=[]
    for line in c.proc.stdout:
        c.log.write(line)
        if 'life_stage' in line:return lines
        if '[JEPA]' in line or 'ERROR' in line or 'Unknown' in line or 'Incorrect' in line:
            print(line.rstrip())
        lines.append(line)
    raise RuntimeError('unexpected server exit')

def actor(tag):
    result=batch('execute as @e[tag='+tag+',limit=1] at @s run jepa inspect')
    return next((dict(re.findall(r'(\w+)=([\w.\-]+)',line)) for line in result if '[JEPA] id=' in line),None)
def spawn(tag,x):
    batch(f'summon cow {x} 190 0 {{Tags:["{tag}"],PersistenceRequired:1b}}')
    return actor(tag)
def status(expected):
    result=batch('jepa rebirth')
    assert any(expected in line for line in result),result

def begin():
    c.launch(3201,25568)
    send('forceload add -32 -32 31 31','tick sprint 500')
    wait_for('Sprint completed')
    for _ in range(30):
        if any('ready_set' in s for s in batch('execute if loaded -9 190 0 if loaded 8 190 0 if loaded 0 190 -9 if loaded -9 190 -9 run say ready_set')):break
    else: raise AssertionError('lab chunks unavailable')
    send('tick sprint 120')
    wait_for('Sprint completed')

def phase1():
    status('mode=FULL chance=30% pending=0')
    batch('fill -14 189 -14 14 189 14 stone','fill -14 190 -14 14 194 14 glass hollow',
          'fill -13 190 -13 13 193 13 air','time set noon','jepa rebirth chance 0')
    original=spawn('stay',8)
    assert original and original['manual']=='false'
    batch('jepa mode test')
    assert actor('stay') is None
    batch('jepa mode hybrid')
    assert actor('stay')['lineage']==original['lineage']
    batch('summon bat 4 192 4 {Tags:["wildbat"]}')
    assert actor('wildbat') is None
    batch('jepa mode full')
    assert actor('wildbat')['species']=='bat'
    batch('jepa spawn bat','jepa clear')
    assert actor('stay')['traits']==original['traits']
    assert spawn('never',-9)
    batch('kill @e[tag=never]')
    status('pending=0 {} deaths=1')
    batch('jepa rebirth chance 100')
    past=spawn('past',0)
    batch('damage @e[tag=past,limit=1] 2 minecraft:in_fire','tick sprint 22')
    wait_for('Sprint completed')
    past=actor('past')
    assert int(past['heat'])>0 and int(past['decisions'])>0,past
    batch('kill @e[tag=past]','jepa spawn villager','jepa clear')
    status('pending=1 {cow=1}')
    batch('save-all flush')
    return original,past

def phase2(stay,past):
    status('mode=FULL chance=100% pending=1 {cow=1}')
    same=actor('stay')
    assert same['life']=='1' and same['lineage']==stay['lineage']
    batch('jepa mode test','jepa mode full')
    status('pending=1 {cow=1}')
    nextlife=spawn('newbody',0)
    for key in ('lineage','traits','heat'):
        assert nextlife[key]==past[key], (key,past,nextlife)
    assert nextlife['life']=='2' and nextlife['trace']=='0.350'
    assert nextlife['hp']=='10.0' and nextlife['damage']=='0'
    status('pending=0')
    another=spawn('other',-8)
    assert another['life']=='1' and another['lineage']!=past['lineage']
    batch('jepa rebirth chance 30')
    status('mode=FULL chance=30% pending=0')
    print('PASS default FULL 30, modes, natural mobs, clear, chance 0 and 100, persistent queue, same species, single claim, cognition retained')
if __name__=='__main__':
    begin()
    try: state=phase1()
    finally: c.stop()
    (lab/'3201.log').rename(lab/'before.log')
    begin()
    try:phase2(*state)
    finally:c.stop()
