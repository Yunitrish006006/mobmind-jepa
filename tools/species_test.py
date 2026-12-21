"""Dedicated server test. No player data, main world edits or shared recording directory."""
import os, shutil, re, struct
os.environ['NANO_SPECIES_TEST']='1'
import capture as c
from capture import lab,root,wait_for,send,barrier
assert c.isolated and not (lab/'jepa/data').is_symlink()
for dest,source in [('active','active'),('approved','previous')]:
    shutil.copy(root/f'server/jepa/{source}.bin',lab/f'jepa/{dest}.bin')

def sprint(n):
    send(f'tick sprint {n}')
    wait_for('Sprint completed')

def inspect():
    out={}
    send('jepa inspect')
    for line in c.proc.stdout:
        c.log.write(line)
        if '[JEPA] inspect actors=' in line:break
        if '[JEPA] id=' in line:
            print(line.rstrip(),flush=True)
            data=dict(re.findall(r'(\w+)=([\w.]+)',line))
            out[data['species']]=data
    return out

def spawn(kind,x,z,yaw=0,y=190):
    return f'execute positioned {x+.5} {y} {z+.5} rotated {yaw} 0 run jepa spawn {kind}'

def run():
    send('jepa mode test','jepa rebirth chance 0','forceload add -32 -32 31 31','time set midnight')
    sprint(200)
    send('fill -24 189 -24 24 189 24 stone','fill -24 190 -24 24 196 24 glass hollow',
         'fill -23 190 -23 23 196 23 air','jepa clear','kill @e[tag=jepa_nano]',
         'fill -23 190 -23 23 190 -23 stone','jepa stats')
    barrier()
    # Block edits can succeed before the arena actually ticks entities.
    # Confirm AI activity with a disposable actor before scoring any trial.
    send(spawn('cow',0,0))
    for _ in range(40):
        sprint(50)
        if int(inspect()['cow']['decisions'])>0:break
    else:
        raise RuntimeError('No active AI in the species arena after 2,000 warmup ticks')
    send('jepa clear')
    barrier()
    send('fill -5 190 2 5 194 2 stone',spawn('cow',0,0),spawn('wolf',0,4,180))
    sprint(12)
    wall=inspect()
    assert all(int(wall[kind]['decisions'])>0 for kind in ('cow','wolf')),wall
    assert wall['cow']['goal']!='flee' and wall['wolf']['goal']!='pursue' and wall['wolf']['hits']=='0',wall
    send('jepa clear','fill -5 190 2 5 194 2 air','fill -3 189 -3 3 189 3 lava',spawn('villager',0,0,0,189))
    sprint(10)
    burnt=inspect()
    assert int(burnt['villager']['damage'])>0,burnt
    send('jepa clear','fill -3 189 -3 3 189 3 stone')
    send('jepa collect start',spawn('villager',-12,0),spawn('zombie',-12,1,180),
         spawn('cow',12,0),spawn('wolf',12,1,180),spawn('slime',0,12),spawn('bat',0,-12,0,192))
    sprint(25)
    early=inspect()
    sprint(280)
    send('jepa collect stop','jepa stats')
    late=inspect()
    send('jepa clear','fill -1 190 1 1 192 1 stone','setblock 0 190 1 oak_door[half=lower,facing=south]',
         'setblock 0 191 1 oak_door[half=upper,facing=south]',spawn('cow',0,0))
    sprint(30)
    cow=inspect()
    send('jepa clear',spawn('villager',0,0))
    sprint(30)
    villager=inspect()
    send('jepa clear','fill -1 190 1 1 192 1 air',spawn('villager',0,0,0,199))
    sprint(60)
    landed=inspect()
    send('fill -12 190 6 12 192 6 stone','fill 6 190 -10 6 192 2 oak_planks',
         'fill -11 190 -9 -7 191 2 stone','fill -5 189 -6 -2 189 -2 water')
    sprint(12000)
    fall=inspect()
    send('jepa stats','jepa reload','jepa rollback','jepa stats')
    assert '/legacy' in wait_for('[JEPA] reload actors=')
    assert '/planner' in wait_for('[JEPA] rollback actors=')
    barrier()
    raw=max((lab/'jepa/data').glob('*.jep')).read_bytes()
    assert raw[:4]==b'JEP2' and (len(raw)-4)%1097==0
    assert set(raw[4::1097])=={0,2,3,4,5,6}
    velocity=[struct.unpack_from('>f',raw,i+9+4*121)[0] for i in range(4,len(raw),1097) if raw[i]==6]
    assert any(abs(v)>.01 for v in velocity)
    print('PASS wall, lava, bat flight, mixed JEP2 data, reload, rollback')
    assert len(early)==6,early
    assert early['cow']['goal']==early['villager']['goal']=='flee'
    for kind in ('wolf','zombie'):
        assert int(early[kind]['hits'])>0,early[kind]
    for kind in ('cow','villager'):
        assert int(early[kind]['damage'])>0,early[kind]
    assert int(late['slime']['jumps'])>0 and late['bat']['jumps']=='0'
    assert cow['cow']['doors']=='0' and int(villager['villager']['doors'])>=1
    assert int(landed['villager']['damage'])>0,landed
    assert int(fall['villager']['model_changed'])>0
    print('PASS species, movement, attack, doors, fall, model')
if __name__=='__main__':
    c.launch(2201,25567)
    try:run()
    finally:c.stop()
