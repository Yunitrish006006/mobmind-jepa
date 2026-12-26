"""Exploratory two-wolf windows, isolated from the frozen 264-trial benchmark."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import md5, sha256
import itertools
import json
import math
from pathlib import Path
import re
import shutil
from uuid import UUID

import herd_benchmark as bench
from herd_report import check, compact, digest, first, group, paired_changes, timings

ROOT = bench.ROOT
BASE = ROOT/'build/window09'
SEED = 90301
WINDOWS = (10, 15, 20, 25)
DESIGN = list(itertools.product(WINDOWS, (1, 2), (-1, 1)))
ORIGINAL = '955d2f03bcbd29e943deffea76f3e3b709e40a9c3a6a04b1172a93f212345fff'
DRIVER = '9f5cb518f7a545a22dab63809bb7be6d5978fa1ef69f396f4c78d22d8cc31738'
DERIVED = '445964374cc378256204d72143743bb78a74edd8daeb31ad1b89eff5c7139c59'


def fixture():
    """Specialize the frozen test source in memory. Keep all AI and sampling intact."""
    check(digest(bench.PROBE)==ORIGINAL and digest(Path(bench.__file__))==DRIVER,
          'herd harness changed')
    source = bench.PROBE.read_text()

    def replace(old, new, count=1):
        nonlocal source
        check(source.count(old)==count, 'unexpected fixture fragment '+old)
        source = source.replace(old, new)

    begin = source.index('        for(String test:List.of(')
    end = source.index('        if(!Herd.MODE', begin)
    replace(source[begin:end], '''        for(int duration:List.of(10,15,20,25))
            for(int pair:List.of(1,2))
                for(int side:List.of(-1,1))
                    lanes.add(new Lane(level,lanes.size(),duration,pair,side));
''')
    replace('int index, String test, int side', 'int index, int duration, int pair, int side')
    replace('this.test = test;', '''this.duration = duration;
            this.test = "window-"+duration+"-"+pair;''')
    replace('final String test;', '''final String test;
        final int duration;
        final int[] targets = new int[2];
        int removed;''')
    begin = source.index('            if (test.equals("choice")')
    end = source.index('            observe(0,visible);', begin)
    replace(source[begin:end], '''            spawn(2, Species.WOLF);
            pose(2,side*3.5,3,90*side);
            wall(1,1);
            spawn(3, Species.WOLF);
            pose(3,side*3.5,0,90*side);
            observe(1,new ArrayList<>());
''')
    replace('for(var peer:(Object[])', '''targets[index] = sight.target==null ? -1 : local(sight.target.getId());
            for(var peer:(Object[])''')
    replace('(test.equals("relay") || test.equals("pulse")) && i==2', 'i>=2')
    replace('String damage,', 'String damage, int attacker,')
    replace('String damage = "";', '''String damage = "";
                int attacker = -1;
                if(m.getHealth()<hp[i] && m.getLastDamageSource().getEntity()!=null)
                    attacker = local(m.getLastDamageSource().getEntity().getId());''')
    replace('toString(),damage,b==null', 'toString(),damage,attacker,b==null')
    start = source.index('            // Remove the single-view')
    stop = source.index('            started=System.nanoTime();', start)
    replace(source[start:stop], '''            for(Lane lane:lanes) if(tick==RELEASE+lane.duration) {
                lane.mobs[2].discard();
                lane.mobs[3].discard();
                lane.removed=tick-RELEASE;
            }
''')
    return source


def provenance():
    probe = sha256(fixture().encode()).hexdigest()
    check(probe==DERIVED, 'derived probe changed')
    return dict(seed=SEED, modes=list(bench.MODES), probe=probe, original=ORIGINAL,
                harness=DRIVER, driver=digest(Path(__file__)),
                analysis=digest(ROOT/'tools/herd_report.py'))


def run(root, jar):
    source = fixture()
    meta = provenance()
    root.mkdir(parents=True)
    shutil.copyfile(jar,root/'nano.jar')
    derived = root/'HerdProbe.java'
    derived.write_text(source)
    check(digest(derived)==DERIVED,'probe write failed')
    # The harness reads PROBE only when compiling. Restore it before any threads start.
    original = bench.PROBE
    try:
        bench.PROBE = derived
        bench.compile_probe(root,root/'nano.jar')
    finally:
        bench.PROBE = original
    meta.update(jar=digest(root/'nano.jar'), model=digest(ROOT/'server/jepa/active.bin'),
                server=digest(ROOT/'server/server.jar'), probeJar=digest(root/'herd.jar'))
    (root/'run.json').write_text(json.dumps(meta,indent=2)+'\n')
    with ThreadPoolExecutor(max_workers=3) as pool:
        runs = [pool.submit(bench.launch,root,SEED,m,25591+i) for i,m in enumerate(bench.MODES)]
        for job in runs:
            job.result()


def outcome(frames, hp, duration):
    check([f['t'] for f in frames]==list(range(1,duration+1)), 'incomplete follow-up')
    hits = []
    for f in frames:
        check(f['goal'] not in ('EAT','REST','SEARCH','FORAGE') and f['hunger']<5400
              and f['fatigue']<7200, 'competing motive')
        check(0<=f['hp']<=hp and bool(f['damage'])==(hp>f['hp']), 'invalid health event')
        if f['damage']:
            hits.append([f['t'],hp-f['hp'],f['damage'],f['attacker']])
        hp = f['hp']
    return hits


def extract(lane):
    a,b,c,d = lane['frames']
    duration = lane['duration']
    for wolf,start in zip((c,d),lane['start'][2:]):
        check(not outcome(wolf,start['hp'],duration), 'unexpected wolf injury')
    row = {k:lane[k] for k in ('test','side','duration','removed','x','y','z','start','preScans',
                                'visible','seesPeer','seesWolf','peerSeesWolf','targets','before','contact')}
    row['trace'] = compact(lane)
    for key,frames,start in zip(('receiver','peer'),(a,b),lane['start']):
        end = frames[-1]
        row[key] = dict(scans=frames[0]['scans'],goal=frames[0]['goal'],sender=frames[0]['sender'],
                        direct=first(frames,'direct'),alarm=first(frames,'alerts'),
                        published=first(frames,'published'),
                        flee=next((f['t'] for f in frames if f['goal']=='FLEE'),None),
                        hits=outcome(frames,start['hp'],end['t'] if end['hp']==0 else 80),
                        last=[end['t'],end['x'],end['z'],end['hp']])
    row.update(x10=round(a[9]['x']*row['side'],5),gap30=gap(a[29],b[29]))
    return row


def gap(a,b):
    return round(math.hypot(a['x']-b['x'],a['z']-b['z']),5)


def trial(root, mode, meta):
    lab = root/f'{SEED}-{mode}'
    for key,path in [('jar','mods/nano.jar'),('model','jepa/active.bin'),('server','server.jar'),
                     ('probeJar','mods/herd.jar')]:
        check(digest(lab/path)==meta[key], 'artifact mismatch '+key)
    trace = lab/'herd.json'
    raw = json.loads(trace.read_text())
    check(raw['mode']==mode and raw['seed']==SEED, 'wrong world')
    return dict(mode=mode,trace=digest(trace),stats=raw['stats'],timing=timings(raw['ns']),
                results=[extract(lane) for lane in raw['lanes']])


def check_start(row, index, design):
    duration,pair,side = design
    test = f'window-{duration}-{pair}'
    x,z = index%4*40-60,index//4*40-60
    check((row['test'],row['side'],row['duration'],row['removed'])==(test,side,duration,duration)
          and (row['x'],row['y'],row['z'])==(x,190,z), 'wrong fixture or removal')
    check(len(row['start'])==len(row['preScans'])==4, 'wrong population')
    poses = [(0,0,0),(0,3,-90*side),(3.5*side,3,90*side),(3.5*side,0,90*side)]
    for i,(animal,(dx,dz,yaw)) in enumerate(zip(row['start'],poses)):
        name = f'{SEED}/{test}/{side}/{i}'.encode()
        uid = UUID(bytes=md5(name).digest(),version=3)  # Java nameUUIDFromBytes
        random = int.from_bytes(uid.bytes[:8],'big',signed=True)
        check(animal['id']==str(uid) and animal['random']==random, 'unexpected UUID or RNG')
        check((animal['x'],animal['y'],animal['z'],animal['yaw'],animal['pitch'])==
              (x+.5+dx,190,z+.5+dz,yaw,0) and animal['ground']
              and animal['hunger']==animal['fatigue']==0 and animal['hp']>0, 'bad start')
    check(row['visible']==[1] and row['seesPeer'] and row['peerSeesWolf']
          and row['targets']==[1,2], 'unpaired vision')


def result(row, mode):
    """Rebuild the original herd metrics from each complete pair."""
    a,b = row['receiver'],row['peer']
    check(row['before']==(0 if mode=='off' else 6), 'unexpected familiarity')
    check(a['direct']!=1 and b['direct']==1, 'unexpected threat detection')
    if a['alarm']==1:
        check(a['sender']==1 and b['published']==1 and a['flee']==1, 'unsupported alert')
    values = dict(test=row['test'],side=row['side'],seed=SEED,direct=a['direct'],alarm=a['alarm'],
                  initialSight=False,flee=a['flee'],x10=row['x10'],gap30=row['gap30'],deaths=0)
    for i,key in enumerate(('receiver','peer')):
        cow = row[key]
        check(cow['scans']==row['preScans'][i]+1, 'missing first decision')
        check((cow['goal']=='FLEE')==(cow['flee']==1), 'wrong initial goal')
        check(mode=='alarm' or cow['alarm'] is None and cow['published'] is None, 'unexpected warning')
        tick,x,z,hp = cow['last']
        check((tick==80 or 1<=tick<80 and hp==0) and 0<=hp<=10
              and row['start'][i]['hp']==10 and math.isfinite(x) and math.isfinite(z), 'bad follow-up')
        prev = 1
        causes = {}
        for t,loss,source,attacker in cow['hits']:
            check(prev<t<=tick and loss>0 and source, 'bad injury')
            if source=='mob':
                check(attacker in (2,3) and t<=row['duration'],'unexpected attacker')
            prev = t
            causes[source] = causes.get(source,0)+1
        check(10-hp==sum(hit[1] for hit in cow['hits']) and (hp>0 or prev==tick), 'bad loss')
        values[key] = dict(lost=10-hp,sources=causes)
        values['deaths'] += hp==0
    values['gap'] = math.dist(a['last'][1:3],b['last'][1:3])
    return values


def summary(trials):
    rows = [dict(mode=t['mode'],results=[result(r,t['mode']) for r in t['results']]) for t in trials]
    data = {}
    for t,trial in zip(rows,trials):
        data[t['mode']] = dict(total=group(t['results']),
            published=sum(r['peer']['published']==1 for r in trial['results']),
            received=sum(r['alarm']==1 for r in t['results']), windows={
            str(duration):group([r for r in t['results'] if r['test'].startswith(f'window-{duration}-')])
            for duration in WINDOWS})
    data['paired'] = {}
    for baseline in rows[:2]:
        paired = paired_changes(rows,baseline['mode'],[r['test'] for r in baseline['results']])
        aligned = [(a,b) for a,b in zip(baseline['results'],rows[2]['results'])
                   if not a['deaths'] and not b['deaths']]
        delta = [(a['gap']>8)-(b['gap']>8) for a,b in aligned]
        paired['apart80'] = dict(better=delta.count(1),tied=delta.count(0),worse=delta.count(-1))
        data['paired'][baseline['mode']] = paired
    return data


def verify(report, jar_sha, model_sha):
    check(report['jar']==jar_sha and report['model']==model_sha,'JAR or weights changed')
    check(all(report[k]==v for k,v in provenance().items()),'protocol changed')
    trials = report['trials']
    check([t['mode'] for t in trials]==list(bench.MODES),'missing mode')
    check(len({t['trace'] for t in trials})==3,'duplicate trace')
    hashes = [report[k] for k in ('jar','model','server','probeJar')]
    hashes.extend(t['trace'] for t in trials)
    hashes.extend(r['trace'] for t in trials for r in t['results'])
    check(all(re.fullmatch('[a-f0-9]{64}',h) for h in hashes),'invalid evidence digest')
    fixtures = []
    for t in trials:
        stats = dict(re.findall(r'(\w+)=(\S+)',t['stats']))
        expected = dict(social=t['mode'],rows='0',profile='FULL',workers='0',navigation='off',
                        spatial='off',failures='0',submitted='0',dropped='0')
        check(all(stats[k]==v for k,v in expected.items()) and int(stats['predictions'])>0
              and stats['model'].endswith('/planner'), 'unexpected inference settings')
        check(len(t['results'])==len(DESIGN),'missing trial')
        paired = []
        for index,(row,design) in enumerate(zip(t['results'],DESIGN)):
            check_start(row,index,design)
            paired.append({k:row[k] for k in ('start','preScans','visible','seesPeer','seesWolf',
                                               'peerSeesWolf','targets')})
        fixtures.append(compact(paired))
    check(len(set(fixtures))==1,'unpaired start')
    check(report['summary']==summary(trials),'stale outcomes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',required=True)
    parser.add_argument('--jar',type=Path,help='omit to reconstruct an existing run')
    parser.add_argument('--output',type=Path)
    args = parser.parse_args()
    if Path(args.run).name!=args.run or args.run in ('.','..',''):
        parser.error('choose one directory name')
    root = BASE/args.run
    if args.jar:
        run(root,args.jar)
    report = json.loads((root/'run.json').read_text())
    report['trials'] = [trial(root,mode,report) for mode in bench.MODES]
    report['summary'] = summary(report['trials'])
    verify(report,report['jar'],report['model'])
    (args.output or root/'window.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    main()
