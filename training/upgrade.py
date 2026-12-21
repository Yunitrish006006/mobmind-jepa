"""Fit v0.2 scoring heads to a v0.1 checkpoint without modifying it."""
from pathlib import Path
import json, time, torch
from data import splits
from model import JEPA
from readout import validate, decode

if __name__=='__main__':
    torch.set_num_threads(1)
    path=Path('server/jepa')
    (train,valid,test),sources=splits(path/'data',1104,1103)
    net,old=JEPA.read(path/'active.bin')
    version=time.time_ns()//1000000
    scores=validate(net,train,valid,test)
    print(json.dumps(scores,indent=2))
    if not scores['pass']:raise SystemExit('readout gate failed')
    name=path/'reports'/str(version)
    name.with_suffix('.bin').write_bytes(net.binary(version))
    x,a,_=test[:256].split([128,16,128],1)
    with torch.no_grad():
        z=net(x,a)
        parity=torch.cat([x,a,z,decode(net,z)],1)
    name.with_suffix('.parity').write_bytes(parity.numpy().astype('>f4').tobytes())
    name.with_suffix('.json').write_text(json.dumps(dict(version=version,base=old,sources=sources,readout=scores),indent=2))
    print(version)
