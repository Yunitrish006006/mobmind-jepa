"""Train and evaluate a multi-step NAN2 checkpoint on the v0.8 habitat protocol."""
import argparse
import copy
from hashlib import sha256
import json
from pathlib import Path
import struct

import numpy as np
import torch

from tools import habitat_export as export, habitats as h
from training import multistep, species as s


def check_manifest(meta, active):
    h.require(meta['splits']==h.SPLITS and meta['reserved']==h.RESERVED and
              meta['settings']==h.old.SETTINGS and meta['ticks']==h.TICKS and
              meta['scenes']==h.SCENES and meta['collector']==export.source_hash(), 'protocol mismatch')
    h.require([w['seed'] for w in meta['worlds']]==h.SEEDS,'incorrect world order')
    for world in meta['worlds']:
        h.require(world['runtime']==meta['worlds'][0]['runtime'] and
                  world['runtime']['jepa/active.bin']==active and not world['players'] and
                  not world['dropped'], 'changed runtime or incomplete capture')
        h.require([r['scene'] for r in world['sessions']]==h.SCENES and
                  sum(r['rows'] for r in world['sessions'])==world['rows'],'incorrect session set')


def load(folder, meta, split):
    series={}
    for world in meta['worlds']:
        seed=world['seed']
        if seed not in h.SPLITS[split]:
            continue
        directory=folder/str(seed)
        h.require({p.stem for p in directory.glob('*.jep')}==set(h.SCENES),'missing or extra recordings')
        for row in world['sessions']:
            scene=row['scene']
            path=directory/(scene+'.jep')
            lost=row['lost']
            h.require(isinstance(lost,list) and (not lost or scene=='wild') and
                      set(lost)<=set(h.cap.SOURCES.values()), 'invalid loss record')
            h.require(dict(export.recording(path,seed,scene),lost=lost)==row,'recording changed')
            data=np.frombuffer(path.read_bytes(),dtype=s.ROW,offset=4)
            for code,name in h.cap.SOURCES.items():
                values=data['values'][data['player']==code]
                series[name,(seed,scene)]=torch.from_numpy(values.astype('f4'))
    return series


def groups(series, species, terrain, source, steps):
    # Keep the natural world, native contact and injected pulses distinguishable.
    windows=[]
    for (name,(_,scene)), rows in series.items():
        kind,_,condition=scene.partition('-')
        if name!=species or terrain!=kind:
            continue
        if source=='unforced' and condition in ('hazard','pulse'):
            continue
        if source in ('pulse','hazard') and condition!=source:
            continue
        windows.append(s.windows(rows,steps))
    return torch.cat(windows)


def evaluate(series, train, active, candidate, base, single):
    rows=torch.cat(list(series.values()))
    latent=s.evaluate(candidate,train,rows)
    latent['active']=s.evaluate(active,train,rows)['model']
    latent['one_step']=s.evaluate(single,train,rows)['model']
    latent['passed']=s.passes(latent) and latent['model']['mse']<=latent['active']['mse']
    cells=[]
    for terrain in (*h.TERRAINS,'wild'):
        for name in h.cap.SOURCES.values():
            for steps in s.HORIZONS:
                sources=('unforced',) if terrain=='wild' else ('all','unforced','hazard','pulse')
                for source in sources:
                    seq=groups(series,name,terrain,source,steps)
                    ref=s.scores(s.rollout(single,seq),s.labels(seq[:,-1])) if len(seq) else None
                    cells.append(dict(species=name,terrain=terrain,source=source,one_step=ref,
                                      motion=s.MOTION.get(name,'ground'),steps=steps,
                                      **s.compare(seq,active,candidate,base)))
    # A controlled pulse cannot stand in for missing natural hazard evidence.
    summaries={}
    for source in ('all','unforced','hazard','pulse'):
        subset=[c for c in cells if c['source']==source]
        valid=[c for c in subset if c['n']]
        summaries[source]=dict(cells=len(subset),passed=sum(c['passed'] for c in subset),
            insufficient=sum(not c['sufficient'] for c in subset),
            better_than_single={key:sum(c['candidate'][key]<c['one_step'][key] for c in valid)
                                for key in ('brier','front_mae_blocks')},
            distance_regressions=sum(c['candidate']['front_mae_blocks']>c['active']['front_mae_blocks'] for c in valid),
            risk_regressions=sum(c['candidate']['brier']>c['active']['brier'] for c in valid))
    # Main gates cover disjoint terrain cells. The overlapping diagnostic
    # slices are separately reported, including their lack of damage evidence.
    primary=[c for c in cells if c['source']=='all' or c['terrain']=='wild']
    return dict(latent=latent,cells=cells,summary=summaries,
                passed=latent['passed'] and all(c['passed'] for c in primary))


@torch.no_grad()
def rollout_bytes(net, series):
    payload=bytearray()
    for steps in s.HORIZONS:
        seq=torch.cat([s.windows(rows,steps) for rows in series.values()])
        pred=net.encoder(seq[:,0,:128])
        actions=seq[:,:,128:144]
        for action in actions.unbind(1):
            pred=net.predictor(torch.cat((pred,action),1))
        payload.extend(struct.pack('>ii',steps,len(seq)))
        block=torch.cat([seq[:,0,:128],actions.flatten(1),pred,s.decode(net,pred)],1)
        payload.extend(block.numpy().astype('>f4').tobytes())
    return bytes(payload)


def run(folder, out, manifest, epochs):
    out=out.resolve()
    h.require(out.is_relative_to(h.BUILD) and not out.exists(),'choose an unused output under build/')
    torch.set_num_threads(1)
    torch.manual_seed(s.SEED)
    h.require(export.sha(manifest)==export.sha(folder/'manifest.json'),'unexpected manifest')
    meta=json.loads(manifest.read_text())
    digest=export.sha(s.ACTIVE)
    check_manifest(meta,digest)
    active,previous=s.JEPA.read(s.ACTIVE)
    training=load(folder,meta,'train')
    validation=load(folder,meta,'valid')
    print('Verified train and validation worlds',flush=True)
    net,epoch,base=multistep.fit(active,training,validation,epochs)
    train,valid=[torch.cat(list(data.values())) for data in (training,validation)]
    torch.manual_seed(s.SEED)
    single,single_epoch=s.fit(copy.deepcopy(active),train,valid,epochs)
    h.require(s.fit_head(single,train)==base,'constant controls differ')
    version=int.from_bytes(sha256(net.binary(0)[16:]).digest()[:8],'big') >> 1
    payload=net.binary(version)
    out.mkdir(parents=True)
    (out/'candidate.bin').write_bytes(payload)
    # Re-open the exact frozen bytes through the NAN2 validator before any test read.
    candidate, actual=s.JEPA.read(out/'candidate.bin')
    h.require(actual==version and version!=previous,'wrong candidate')
    print('Frozen',version,'epoch',epoch,flush=True)
    final=load(folder,meta,'test')
    test=torch.cat(list(final.values()))
    paths={'candidate.parity':s.parity(candidate,test),'rollout.parity':rollout_bytes(candidate,final)}
    for name,buf in paths.items():
        (out/name).write_bytes(buf)
    report=dict(version=version,previous=previous,seed=s.SEED,torch=str(torch.__version__),
                worlds=h.SPLITS,reserved=h.RESERVED,active_sha256=digest,manifest_sha256=export.sha(manifest),
                candidate_sha256=sha256(payload).hexdigest(),epoch=epoch,max_epochs=epochs,one_step_epoch=single_epoch,
                one_step_sha256=sha256(single.binary(0)).hexdigest(),
                fixtures={name:sha256(buf).hexdigest() for name,buf in paths.items()},
                rows=dict(train=len(train),valid=len(valid),test=len(test)),
                overlap=dict(train_valid=s.overlap(train,valid),train_test=s.overlap(train,test),
                             valid_test=s.overlap(valid,test)),
                constant=dict(damage=base[0],front_normalized=base[1]),approved=False,
                valid=evaluate(validation,train,active,candidate,base,single),
                test=evaluate(final,train,active,candidate,base,single))
    report['offline_passed']=report['valid']['passed'] and report['test']['passed']
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    for part in ('valid','test'):
        print(part,report[part]['summary'])
    print('offline_passed',report['offline_passed'],'approved',report['approved'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--manifest',type=Path,default=s.ROOT/'docs/benchmarks/v081/manifest.json')
    parser.add_argument('--epochs',type=int,default=s.EPOCHS)
    args=parser.parse_args()
    run(args.folder,args.out,args.manifest,args.epochs)
