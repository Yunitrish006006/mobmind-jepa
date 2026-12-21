from pathlib import Path
import numpy as np
import torch

ROW = np.dtype([('player','u1'), ('seed','>i8'), ('values','>f4',(272,))])
assert ROW.itemsize == 1097

def load(path):
    with path.open('rb') as handle:
        magic=handle.read(4)
        if magic not in (b'JEP1',b'JEP2') or (path.stat().st_size-4)%ROW.itemsize:
            raise ValueError(f'bad header or incomplete recording: {path}')
        rows = np.fromfile(handle, dtype=ROW)
    if not len(rows): return None
    v = rows['values'].astype('f4')
    if not np.isfinite(v).all() or abs(v).max()>100 or rows['player'].max()>(1 if magic==b'JEP1' else 6):
        raise ValueError(f'invalid sample: {path}')
    for obs in [v[:,:128], v[:,144:]]:
        rays=obs[:,:120].reshape(-1,8)
        if not (np.allclose(rays[:,1:].sum(1),1) and (rays[:,0]>=0).all() and (rays[:,0]<=1.001).all()):
            raise ValueError(f'invalid rays: {path}')
    return set(map(int,np.unique(rows['seed']))), int((rows['player']==1).sum()), torch.from_numpy(v)

def splits(directory,valid_seed,test_seed):
    if valid_seed==test_seed: raise ValueError('validation and test seeds must differ')
    result=[[],[],[]]
    sources=[]
    for path in sorted(directory.glob('*.jep')):
        data=load(path)
        if data is None:continue
        seeds, players, values=data
        groups={1 if s==valid_seed else 2 if s==test_seed else 0 for s in seeds}
        if len(groups)!=1: raise ValueError('session crosses splits: '+str(path))
        group=groups.pop()
        sources.append(dict(session=path.name,split=['train','valid','test'][group],players=players,rows=len(values)))
        result[group].append(values)
    if not all(result): raise ValueError('collect separate train, validation and test worlds first')
    return [torch.cat(parts) for parts in result],sources
