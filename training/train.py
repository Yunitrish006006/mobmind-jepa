"""Offline candidate evaluation. No network calls and no changes to active.bin."""
import argparse
import json
import os
from pathlib import Path
import time
import subprocess
import torch
from data import splits
from readout import validate,decode
from model import JEPA, fit, evaluate

def atomic_write(path,buf):
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(buf)
    os.replace(tmp,path)

def passes(stats):
    return (stats['latent_std']>.1 and stats['effective_rank']>=4
            and stats['latent_mse']<stats['latent_hold']
            and stats['model']['mse']<min(stats['hold']['mse'],stats['no_action']['mse']))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dir',type=Path,default=Path('server/jepa'))
    parser.add_argument('--valid-seed',type=int,default=1104)
    parser.add_argument('--test-seed',type=int,default=1103)
    parser.add_argument('--epochs',type=int,default=50,choices=range(1,51),metavar='1..50')
    parser.add_argument('--force',action='store_true',help='train before 50k new rows, still run all gates')
    parser.add_argument('--scratch',action='store_true',help='reinitialize network even when active.bin exists')
    args=parser.parse_args()
    torch.set_num_threads(1)
    torch.manual_seed(2071)
    loc=args.dir
    (train,valid,test),sources=splits(loc/'data',args.valid_seed,args.test_seed)
    total=len(train)
    log=loc/'reports'
    log.mkdir(exist_ok=True)
    state=log/'last.json'
    prev=json.loads(state.read_text())['rows'] if state.exists() else 0
    print('Samples (train, valid, test)',total,len(valid),len(test),flush=True)
    if not args.force and total-prev<(50000 if prev else 10000):
        print('Waiting for new experience. New train rows:',total-prev)
        return
    old=None
    if (loc/'active.bin').exists():
        old,old_id=JEPA.read(loc/'active.bin')
    net=JEPA()
    if old and not args.scratch:
        net.load_state_dict(old.state_dict())
    # Full replay initially; bound epoch cost later by mixing recent and historical rows.
    if total>100000:
        train=torch.cat([train[-50000:],train[torch.randperm(total-50000)[:50000]]])
    net,epoch=fit(net,train,valid,args.epochs)
    version=time.time_ns()//1000000
    report=dict(version=version,rows=total,epoch=epoch,sources=sources)
    approved=True
    for group,held in [('validation',valid),('test',test)]:
        stats=evaluate(net,train,held)
        approved=approved and passes(stats)
        if old:
            report['previous']=old_id
            stats['previous']=evaluate(old,train,held)['model']
            approved=approved and stats['model']['mse']<=stats['previous']['mse']
        report[group]=stats
    report['readout']=validate(net,train,valid,test)
    approved=approved and report['readout']['pass']
    report['approved']=approved
    print(json.dumps(report,indent=2))
    data=json.dumps(report,indent=2,allow_nan=False).encode()
    atomic_write(log/f'{version}.json',data)
    atomic_write(log/f'{version}.bin',net.binary(version))
    with torch.no_grad():
        x,a,_=test[:256].split([128,16,128],1)
        pred=net(x,a)
        parity=torch.cat([x,a,pred,decode(net,pred)],1).numpy().astype('>f4')
        atomic_write(log/f'{version}.parity',parity.tobytes())
    if approved:
        root=Path(__file__).resolve().parents[1]
        java=root/'tools/jdk/bin'
        subprocess.run([java/'javac','-d','build/test','src/nano/Model.java','tests/Parity.java'],
                       cwd=root,check=True)
        subprocess.run([java/'java','-cp','build/test','nano.Parity',
                       (log/f'{version}.bin').resolve(),(log/f'{version}.parity').resolve()],
                       cwd=root,check=True)
        atomic_write(loc/'approved.bin',net.binary(version))
    atomic_write(state,data)
    if approved: print('Candidate ready. Use /jepa reload to activate.')
    if not approved: raise SystemExit('Candidate rejected. Active weights untouched.')

if __name__=='__main__':main()
