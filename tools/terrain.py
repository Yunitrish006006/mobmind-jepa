"""Extra labelled-by-session environment variety, in the disposable lab only."""
import capture as lab
from capture import send,wait_for,barrier

def terrain():
    send('forceload add -32 -32 31 31','tick sprint 180')
    wait_for('Sprint completed')
    send('fill -22 186 -22 22 189 22 stone','fill -22 190 -22 22 196 22 glass hollow',
         'fill -21 190 -21 21 196 21 air','fill -21 189 -21 21 189 21 grass_block',
         'fill -21 190 -21 -3 195 -3 stone','fill -20 190 -20 -3 193 -5 air',
         'fill -15 190 -18 -13 193 -13 stone','fill -9 190 -11 -6 193 -10 andesite',
         'fill 5 189 -19 17 189 -8 water','fill 6 188 -17 14 188 -10 water',
         'fill 7 190 7 18 194 18 oak_planks hollow','fill 7 190 10 7 192 12 air',
         'setblock 14 190 8 crafting_table','setblock 16 190 8 chest',
         'summon cow 0 190 0','summon sheep -7 190 10')
    for x in (-19,-12,-6):
        for z in (4,11,18):
            send(f'fill {x-2} 194 {z-2} {x+2} 196 {z+2} oak_leaves[persistent=true]',
                 f'fill {x} 190 {z} {x} 194 {z} oak_log')
    barrier()

def occlusion():
    look='execute positioned 0.5 210 0.5 rotated 0 0 run jepa look'
    send('fill -2 209 -1 2 209 9 stone','summon villager 0.5 210 5.5 {NoAI:1b}',look)
    assert 'center=living' in wait_for('center=')
    send('fill -1 210 3 1 213 3 stone',look)
    assert 'center=solid' in wait_for('center=')
    send('fill -1 210 3 1 213 3 air',look)
    assert 'center=living' in wait_for('center=')

if __name__=='__main__':
    lab.launch(1107)
    try:
        terrain()
        occlusion()
        for x in (-17,-11,-4,2,9,15):
            for z in (-19,-14,-7,2,9,15):
                send(f'execute positioned {x+.5} 190 {z+.5} rotated {x*z%360} 0 run jepa spawn')
        barrier()
        send('jepa collect start','tick sprint 5100')
        wait_for('Sprint completed')
        send('jepa collect stop','jepa stats')
        wait_for('[JEPA] stats')
    finally:lab.stop()
