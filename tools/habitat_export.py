"""Reconcile all seven local capture logs against their NPC-only recordings."""
import argparse
from pathlib import Path
import json
import re
import shutil
import struct
import tempfile
if __package__:
    from . import habitats as h
else:
    import habitats as h

cap, sha, require = h.cap, h.old.sha, h.require


def recording(path,seed,scene):
    session=cap.summarize(path,seed)
    session.pop('recording')
    session.update(scene=scene,sha256=sha(path))
    for r in session['sources'].values():
        r['moving']=0
        require(0<r['rows']<=h.TICKS//5, 'impossible row count')
        if scene.endswith('-pulse'):
            require(5<=r['damage_events']<=7, f'{seed}/{scene} pulse coverage {r}')
    with path.open('rb') as f:
        f.read(4)
        while buf:=f.read(cap.ROW.size):
            code,_,*v=cap.ROW.unpack(buf)
            name=cap.SOURCES[code]
            moving=(abs(v[121])>.01 and not v[124] if name=='bat' else
                    v[132]>0 and v[124]==1 and v[268]==0 if name=='slime' else
                    v[124]==1 and abs(v[120])+abs(v[122])>.01)
            session['sources'][name]['moving']+=int(moving)
    return session


def describe(lab,seed):
    require(lab.resolve().parent==h.BUILD and lab.name.startswith('rebirth-'),'expected isolated lab')
    require(json.loads((lab/'jepa/settings.json').read_text())==h.old.SETTINGS,'runtime settings')
    props=(lab/'server.properties').read_text().splitlines()
    require({f'level-seed={seed}','server-ip=127.0.0.1','difficulty=normal'}<=set(props),'wrong world')
    runtime={key:sha(lab/key) for key in h.RUNTIME}
    data=lab/'jepa/data'
    require({p.stem for p in data.glob('*.jep')}==set(h.SCENES),'recording set')
    active=(lab/'jepa/active.bin').read_bytes()
    model=str(struct.unpack('>q',active[4:12])[0])+'/planner'
    log=lab/f'{seed}.log'
    text=log.read_text()
    require(not re.search(r'joined the game|left the game|capture stopped:|\[JEPA\] java\.|/ERROR\]',text),
            'actor or recorder error')
    stages=text.split('jepa_capture_stage')
    inspections=[s.splitlines() for s in stages if '[JEPA] id=' in s and 'There are 0 of a max of' in s]
    require(len(inspections)==2*len(h.SCENES),'missing actor inspections')
    stamps=list(map(int,re.findall(r'The game time is (\d+)',text)))
    stats=[cap.fields(s) for s in text.splitlines() if '[JEPA] collect stop ' in s]
    n=h.TICKS//h.STEP+1
    require(len(stamps)==n*len(h.SCENES) and len(stats)==len(h.SCENES),'missing intervals')
    sessions=[]
    rows=0
    for i,scene in enumerate(h.SCENES):
        h.check(inspections[2*i],seed,scene,True)
        lost=h.check(inspections[2*i+1],seed,scene,False)
        times=stamps[i*n:(i+1)*n]
        require(times==[times[0]+h.STEP*j for j in range(n)],'unexpected game time')
        session=recording(data/(scene+'.jep'),seed,scene)
        session['lost']=lost
        rows+=session['rows']
        expected=dict(actors=str(6-len(lost)),model=model,workers='0',submitted='0',failures='0',dropped='0',rows=str(rows))
        require(all(stats[i].get(k)==v for k,v in expected.items()),f'recorder mismatch {seed} {scene}')
        sessions.append(session)
    return dict(seed=seed,rows=rows,runtime=runtime,model=model,players=0,dropped=0,
                log_sha256=sha(log),sessions=sessions)


def source_hash():
    return {Path(mod.__file__).name:sha(Path(mod.__file__)) for mod in (h,cap,h.old)}


def verify(labs):
    require(set(labs)==set(h.SEEDS),'seven independent worlds required')
    worlds=[describe(labs[s],s) for s in h.SEEDS]
    runtime=worlds[0]['runtime']
    require(all(w['runtime']==runtime for w in worlds),'runtime or weights changed')
    require(runtime['jepa/active.bin']==sha(cap.SERVER/'jepa/active.bin'),'active weights differ')
    for group in h.SPLITS.values():
        sessions=[session for w in worlds if w['seed'] in group for session in w['sessions']]
        for name in cap.SOURCES.values():
            require(sum(r['sources'][name]['moving'] for r in sessions)>0,'no movement for '+name)
    out=Path(tempfile.mkdtemp(prefix='habitats-',dir=h.BUILD))
    for w in worlds:
        seed=w['seed']
        folder=out/str(seed)
        folder.mkdir()
        for s in w['sessions']:
            name=s['scene']+'.jep'
            shutil.copyfile(labs[seed]/'jepa/data'/name,folder/name)
            require(sha(folder/name)==s['sha256'],'copy mismatch')
    h.old.write(out/'manifest.json',dict(splits=h.SPLITS,reserved=h.RESERVED,ticks=h.TICKS,
        scenes=h.SCENES,collector=source_hash(),worlds=worlds,settings=h.old.SETTINGS))
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('labs',type=Path,nargs=len(h.SEEDS),help='one lab per seed in ascending order')
    args=parser.parse_args()
    print(verify(dict(zip(h.SEEDS,args.labs))))
