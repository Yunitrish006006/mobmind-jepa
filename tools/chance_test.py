"""Exercise the deployed 30% setting without changing the main world."""
from rebirth_test import begin, batch, c
import re

def check():
    lines=batch('tick freeze','jepa rebirth','fill -12 189 -12 12 189 12 stone')
    assert any('mode=FULL chance=30% pending=0' in line for line in lines)
    cmds=[f'summon cow {x} 190 {z} {{Tags:["roll_test"],PersistenceRequired:1b}}'
          for x in range(-9,10,2) for z in range(-9,10,2)]
    lines=batch(*cmds,'kill @e[tag=roll_test]','jepa rebirth')
    report=next(s for s in lines if 'mode=FULL' in s)
    fields=dict(re.findall(r'(\w+)=(\d+)',report))
    assert int(fields['deaths'])==100 and 0<int(fields['pending'])<100,report
    assert fields['pending']==fields['queued']==fields['cow']
    print('PASS 100 deaths at 30%, pending:',fields['pending'])
    batch('tick unfreeze')
if __name__=='__main__':
    begin()
    try:check()
    finally:c.stop()
