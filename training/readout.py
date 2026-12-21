"""Two small readouts from the predicted latent. Fit only on training worlds."""
import torch
from torch import nn

def labels(rows):
    x,_,y=rows.split([128,16,128],1)
    damaged=((y[:,123]<x[:,123]-1e-5)|(y[:,127]>x[:,127])).float()
    return damaged, y[:,56]  # centre ray, normalized distance

@torch.no_grad()
def fit_head(net,train):
    x,a,_=train.split([128,16,128],1)
    z=net(x,a).double()
    features=torch.cat((z,torch.ones(len(z),1)),1)
    damaged,space=labels(train)
    # Penalized logistic regression using Newton steps and an unpenalized intercept.
    if damaged.sum()<5 or (1-damaged).sum()<5:
        raise ValueError('insufficient damage or non-damage observations for risk readout')
    regularizer=torch.eye(33,dtype=torch.double)*2
    regularizer[-1,-1]=0
    w=torch.zeros(33,dtype=torch.double)
    for _ in range(20):
        p=(features@w).sigmoid()
        h=features.T@(features*(p*(1-p))[:,None])+regularizer
        step=torch.linalg.solve(h,features.T@(p-damaged)+regularizer@w)
        w-=step
        if step.abs().max()<1e-7:break
    clearance=torch.linalg.solve(features.T@features+regularizer,features.T@space.double())
    net.head=torch.stack((w,clearance)).float()
    if not net.head.isfinite().all() or net.head.abs().max()>100:
        raise ValueError('invalid readout')
    return float(damaged.mean()),float(space.mean())

def decode(net,z):
    raw=z@net.head[:,:32].T+net.head[:,32]
    return torch.stack((raw[:,0].sigmoid(),raw[:,1].clamp(0,1)),1)

@torch.no_grad()
def metrics(net,held,base):
    x,a,_=held.split([128,16,128],1)
    risk,space=decode(net,net(x,a)).T
    d,c=labels(held)
    return dict(n=len(d),damage_events=int(d.sum()),brier=float(((risk-d)**2).mean()),
                constant_brier=float(((d-base[0])**2).mean()),
                estimated_risk_on_damage=float(risk[d.bool()].mean()) if d.any() else None,
                estimated_risk_on_no_damage=float(risk[~d.bool()].mean()) if (1-d).any() else None,
                clearance_mae=float((c-space).abs().mean()*12),
                constant_clearance_mae=float((c-base[1]).abs().mean()*12))

def validate(net,train,valid,test):
    base=fit_head(net,train)
    scores={k:metrics(net,b,base) for k,b in [('validation',valid),('test',test)]}
    scores['pass']=all(m['damage_events'] and m['brier']<m['constant_brier']
                       and m['clearance_mae']<m['constant_clearance_mae'] for m in scores.values())
    return scores
