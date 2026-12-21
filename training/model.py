import copy
import struct
import zlib
import torch
from torch import nn
import numpy as np

def network(width):
    return nn.Sequential(nn.Linear(width,64),nn.ReLU(),nn.Linear(64,32))

class JEPA(nn.Module):
    def __init__(self):
        super().__init__()
        self.head=None
        self.encoder=network(128)
        self.predictor=network(48)
        assert sum(p.numel() for p in self.parameters())==15552

    def forward(self,x,a):
        return self.predictor(torch.cat((self.encoder(x),a),1))

    def binary(self,version):
        payload=b''.join(p.detach().numpy().astype('>f4').tobytes() for p in self.parameters())
        if self.head is not None:
            payload+=self.head.numpy().astype('>f4').tobytes()
        magic=b'NAN2' if self.head is not None else b'NAN1'
        return struct.pack('>4sqI',magic,version,zlib.crc32(payload))+payload

    @classmethod
    def read(cls,path):
        buf=path.read_bytes()
        magic,version,crc=struct.unpack('>4sqI',buf[:16])
        if len(buf)!={b'NAN1':62224,b'NAN2':62488}.get(magic) or zlib.crc32(buf[16:])!=crc:
            raise ValueError('invalid model')
        model=cls()
        weights=torch.from_numpy(np.frombuffer(buf[16:],'>f4').astype('f4'))
        if not weights.isfinite().all() or weights.abs().max()>100: raise ValueError('bad weights')
        nn.utils.vector_to_parameters(weights[:15552],model.parameters())
        if magic==b'NAN2':model.head=weights[15552:].reshape(2,33)
        return model,version

def batch_loss(model,teacher,batch):
    x,a,y=batch.split([128,16,128],1)
    z=model.encoder(x)
    pred=model.predictor(torch.cat((z,a),1))
    with torch.no_grad():
        target=teacher(y)
    centered=z-z.mean(0)
    cov=centered.T@centered/(len(z)-1)
    var=cov.diagonal()
    variance=torch.relu(1-(var+1e-4).sqrt()).mean()
    covariance=(cov.square().sum()-var.square().sum())/32
    return (pred-target).square().mean()+variance+.04*covariance

@torch.no_grad()
def evaluate(model,train,held):
    # A frozen linear readout for future observations. All probes fit only training rows.
    x,a,y=held.split([128,16,128],1)
    tx,ta,ty=train.split([128,16,128],1)
    pred=model(x,a)
    z=model.encoder(x)
    target=model.encoder(y)
    def readout(features,query):
        f=features.double()
        center=f.mean(0)
        f-=center
        w=torch.linalg.solve(f.T@f+torch.eye(f.shape[1])*1.,f.T@ty.double())
        return ((query.double()-center)@w).float()+ty.mean(0)
    def metrics(estimate):
        rays=estimate[:,:120].reshape(-1,8)
        actual=y[:,:120].reshape(-1,8)
        return dict(mse=float((estimate-y).square().mean()),
                    distance_mae_blocks=float((rays[:,0]-actual[:,0]).abs().mean()*12),
                    hit_accuracy=float((rays[:,1:].argmax(1)==actual[:,1:].argmax(1)).float().mean()),
                    self_mae=float((estimate[:,120:]-y[:,120:]).abs().mean()))
    singular=torch.linalg.svdvals(z-z.mean(0))
    p=singular/singular.sum().clamp_min(1e-9)
    return dict(model=metrics(readout(model(tx,ta),pred)),hold=metrics(x),
                no_action=metrics(readout(model.encoder(tx),z)),
                latent_mse=float((pred-target).square().mean()),
                latent_hold=float((z-target).square().mean()),
                latent_std=float(z.std(0).mean()),
                effective_rank=float(torch.exp(-torch.special.xlogy(p,p).sum())))

def fit(model,train,valid,epochs):
    teacher=copy.deepcopy(model.encoder).requires_grad_(False)
    optimizer=torch.optim.AdamW(model.parameters(),lr=.001)
    best=float('inf')
    sample=train[torch.randperm(len(train))[:16000]]
    for epoch in range(1,epochs+1):
        for indices in torch.randperm(len(train)).split(256):
            if len(indices)<2:continue
            loss=batch_loss(model,teacher,train[indices])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            with torch.no_grad():
                for t,p in zip(teacher.parameters(),model.encoder.parameters()):
                    t.lerp_(p,.01)
        stats=evaluate(model,sample,valid)
        score=stats['model']['mse']
        print(f"epoch={epoch} probe={score:.6f} persistence={stats['hold']['mse']:.6f} no_action={stats['no_action']['mse']:.6f} std={stats['latent_std']:.3f} rank={stats['effective_rank']:.1f}",flush=True)
        if score<best:
            best,checkpoint,chosen=score,copy.deepcopy(model),epoch
        elif epoch-chosen>=7:break
    return checkpoint,chosen
