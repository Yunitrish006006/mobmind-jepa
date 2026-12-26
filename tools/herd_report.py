"""Reconstruct paired, unfiltered herd outcomes from isolated server traces."""
from argparse import ArgumentParser
from collections import Counter
import re
from hashlib import sha256
import json
from math import ceil, hypot
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
MODES = ('off', 'familiar', 'alarm')
SEEDS = [90241, 90242, 90243, 90244]
CHOICE = ('choice', 'reload', 'forget')
CONTROL = ('safe', 'blind', 'stranger', 'pain')
RISK = ('wolf', 'fire')
LANES = [(test, side) for test in CHOICE+CONTROL+RISK+('relay','chase','pulse')
         for side in (-1,1) if side==-1 or test not in ('reload','forget')]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compact(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def first(frames, key):
    return next((f['t'] for f in frames if f[key]), None)


def injury(frames):
    return dict(first=first(frames,'damage'),lost=10-frames[-1]['hp'],
                sources=dict(Counter(f['damage'] for f in frames if f['damage'])))


def lane_result(lane):
    test,side=lane['test'],lane['side']
    a,b,c,relay=lane['frames']
    for i,frames in enumerate(lane['frames']):
        if i>=len(lane['start']):
            check(not frames,'unpaired animal')
            continue
        end=1 if i==2 and test=='relay' else 20 if i==2 and test=='pulse' else 80
        check([f['t'] for f in frames]==list(range(1,len(frames)+1)), 'frame gap')
        check(bool(frames) and (len(frames)==end or len(frames)<end and frames[-1]['hp']==0), 'truncated follow-up')
        check(all(f['goal'] not in ('EAT','REST','SEARCH','FORAGE') and
                  f['hunger']<5400 and f['fatigue']<7200 for f in frames), 'competing motive')
    check(len(lane['start'])==(2 if test=='safe' else 4 if test in ('relay','chase') else 3),
          'wrong population')
    check(all(s['ground'] and s['hunger']==s['fatigue']==0 and s['hp']>0
              for s in lane['start']), 'bad release')
    check(a[0]['scans']==lane['preScans'][0]+1, 'delayed receiver decision')
    if test in CHOICE:
        check(a[0]['goal']=='GROUP' and a[0]['target'] in (1,2), 'missing target decision')
        check(set(lane['visible'])=={1,2}, 'choice requires both cows in the first scan')
    elif test!='safe':
        check(lane['peerSeesWolf'] and not lane['seesWolf'], 'wolf exposure')
    check(lane['seesPeer']==(test!='blind'), 'peer visibility')
    for previous,frame in zip([None]+a,a):
        old=previous['alerts'] if previous else 0
        if frame['alerts']>old:
            t=frame['t']
            check(frame['sender']==1 and frame['goal']=='FLEE' and not frame['direct']
                  and any(v['published'] and v['direct'] for v in b[max(0,t-15):t]),'invalid sender history')
    if test in RISK+('chase','relay','pulse','stranger','pain','blind'):
        check(b[0]['scans']==lane['preScans'][1]+1,'missing first sender decision')
        check(a[0]['direct']==0 and b[0]['direct']==1 and 'FLEE'==b[0]['goal'],'exposure mismatch')
    if test not in CHOICE:
        check(lane['visible']==([] if test=='blind' else [1]),'incorrect cow scan')
    if test in CONTROL:
        check(a[0]['direct']==0,'contaminated control')
    if test=='stranger':
        check(lane['before']==0,'stranger already familiar')
    if test!='pain':
        check(not a[0]['damage'] and not b[0]['damage'],'release damage')
    def gap(t):
        return round(hypot(a[t]['x']-b[t]['x'],a[t]['z']-b[t]['z']),5)
    result=dict(directStimulus=b[0]['goal']=='FLEE' and b[0]['direct']==1,
                peerScanned=b[0]['scans']==lane['preScans'][1]+1,
                publisher=first(b,'published'),test=test,side=side,contact=lane['contact'],before=lane['before'],
                restored=lane['restored'],visible=lane['visible'],goal=a[0]['goal'],
                target=a[0]['target'],peerDirect=first(b,'direct'),direct=first(a,'direct'),
                initialSight=bool(a[0]['direct']),sender=a[0]['sender'],away1=round(-a[0]['x']*side,5),
                airborne=not a[0]['ground'],alert2=a[1]['sender']==1,damage1=a[0]['damage'],
                warningTicks=sum(f['sender']==1 for f in a),alarm=first(a,'alerts'),flee=next((f['t'] for f in a if f['goal']=='FLEE'),None),
                earlyPeer=first(b,'alerts'),warningEnd=max((f['t'] for f in a if f['sender']==1),default=0),
                z10=round(a[9]['z'],5),x10=round(a[9]['x']*side,5),receiver=injury(a),peer=injury(b),
                deaths=sum(f[-1]['hp']==0 for f in (a,b)),
                gap30=gap(29),gap=gap(-1))
    if test=='relay':
        decision=lane['relayDecision']
        check(decision==1 and relay[0]['scans']==lane['preScans'][3]+1
              and relay[0]['goal'] in ('EXPLORE','GROUP','FLEE') and not first(relay,'direct'),
              'relay must decide before turning without a direct sighting')
        check(lane['relayVisible']==[0] and len(c)==1,'uncontrolled relay')
        result.update(relayTick=decision,relayGoal=relay[0]['goal'],
                      relayScan=lane['relayScan'],relayBond=lane['relayBond'],active=lane['incomingAtScan'],
                      published=first(a,'published'),relayStrength=lane['relayStrength'],relayVisible=lane['relayVisible'],
                      forwarded=first(relay,'alerts'),lastAlarm=max((f['t'] for f in a if f['sender']==1),default=0))
    return result


def group(rows):
    n=len(rows)
    lost=[a[key]['lost'] for a in rows for key in ('receiver','peer')]
    return dict(n=n,firstFlee=sum(r['flee']==1 and not r['initialSight'] for r in rows),
                neverFled=sum(r['flee'] is None for r in rows),
                beforeSight=sum(r['flee'] is not None and (not r['direct'] or r['direct']>r['flee']) for r in rows),
                firstFleeOr81=median(r['flee'] or 81 for r in rows),
                early=sum(r['alarm']==r['flee']==1 and not r['initialSight'] for r in rows),
                directSight=sum(bool(r['direct']) for r in rows),
                moved=sum(r['x10']<0 for r in rows),medianEscape=round(-median(r['x10'] for r in rows),4),
                anyHurt=sum(bool(r['receiver']['lost'] or r['peer']['lost']) for r in rows),
                hurt=sum(h>0 for h in lost),damage=sum(lost),
                receiverHurt=sum(r['receiver']['lost']>0 for r in rows),
                receiverLoss=sum(r['receiver']['lost'] for r in rows),
                causes=dict(sum((Counter(r[k]['sources']) for r in rows for k in ('receiver','peer')),Counter())),
                split=sum(r['deaths']>0 or r['gap']>8 for r in rows),
                apart80=sum(not r['deaths'] and r['gap']>8 for r in rows),
                survivingPairs=sum(not r['deaths'] for r in rows),
                apart30=sum(r['gap30']>8 for r in rows),
                distance30=round(median(r['gap30'] for r in rows),5),
                deaths=sum(r['deaths'] for r in rows))


def control_rates(rows):
    return dict(n=len(rows),first=sum(r['alarm']==1 for r in rows),
                any=sum(r['alarm'] is not None for r in rows),flee=sum(r['flee']==1 for r in rows))


def paired_changes(trials, comparator, tests):
    """Count discordant pairs. A tie includes both zero and both one."""
    def index(mode):
        return {(r['seed'],r['test'],r['side']):r for trial in trials if trial['mode']==mode
                for r in trial['results'] if r['test'] in tests}
    baseline,alarm=index(comparator),index('alarm')
    check(baseline.keys()==alarm.keys(), 'missing paired outcome')
    endpoints={
        'receiverHurt':lambda r: r['receiver']['lost']>0,
        'anyHurt':lambda r: bool(r['receiver']['lost'] or r['peer']['lost']),
        'apart30':lambda r: r['gap30']>8,
        'split':lambda r: r['deaths']>0 or r['gap']>8,
    }
    result={}
    for metric,endpoint in endpoints.items():
        diff=Counter(int(endpoint(baseline[k]))-int(endpoint(alarm[k])) for k in alarm)
        result[metric]=dict(better=diff[1],tied=diff[0],worse=diff[-1])
    return result


def summary(trials):
    result={}
    for mode in MODES:
        rows=[row for t in trials if t['mode']==mode for row in t['results']]
        choice=[r for r in rows if r['test']=='choice']
        danger=[r for r in rows if r['test'] in RISK]
        controls=[r for r in rows if r['test'] in CONTROL]
        result[mode]=dict(
            choice=sum(r['target']==1 and r['x10']>0 for r in choice),
            reload=sum(r['restored']>=3 and r['target']==1 and r['x10']>0 for r in rows if r['test']=='reload'),
            forget=sum(r['target']==2 and r['x10']<0 for r in rows if r['test']=='forget'),
            controls={k:control_rates([r for r in controls if r['test']==k]) for k in CONTROL},
            relay=dict(n=sum(r['test']=='relay' for r in rows),
                       alerted=sum(r['alarm']==1 for r in rows if r['test']=='relay'),
                       forwarded=sum(r['forwarded'] is not None for r in rows if r['test']=='relay')),
            falseAlerts=sum(r['alarm']==1 for r in controls),risk=group(danger),
            terrain={k:group([r for r in rows if r['test']==k]) for k in (*RISK,'chase','pulse')},
            pairedWorlds={str(t['seed']):group([r for r in t['results'] if r['test'] in RISK])
                          for t in trials if t['mode']==mode})
    baseline=result['off']['risk']
    alarm=result['alarm']['risk']
    n=baseline['n']
    benefit=[baseline[k]-alarm[k] for k in ('anyHurt','split')]
    for mode in MODES:
        rows=[r for t in trials if t['mode']==mode for r in t['results']]
        result[mode]['initialEscape']=sum(r['away1']>0 for r in rows if r['test'] in RISK)
        result[mode]['jumpAlerts']=sum(r['airborne'] and r['alert2'] for r in rows if r['test'] in RISK)
        result[mode]['jumpStarts']=sum(r['airborne'] for r in rows if r['test'] in RISK)
    result['herdBenefit']=0<baseline['anyHurt']<n and 0<alarm['anyHurt']<n and min(benefit)>=0 and 10*max(benefit)>=n
    result['paired']={mode:{k:paired_changes(trials,mode,tests)
                            for k,tests in [('risk',RISK),('pulse',('pulse',)),('chase',('chase',))]}
                      for mode in ('off','familiar')}
    return result


def timings(ns):
    check(len(ns)==380 and all(0<ai and 0<tick for ai,tick in ns),'incomplete timing')
    def window(values):
        def ms(col):
            return [round(sorted(col)[ceil(len(col)*p/100)-1]/1e6,6) for p in (50,95,99)]
        return dict(n=len(values),ai=ms([v[0] for v in values]),window=ms([v[1] for v in values]))
    return dict(steady=window(ns[:300]),exposure=window(ns[300:]))


def read_trial(path, seed, mode, meta):
    check(digest(path/'mods/herd.jar')==digest(path.parent/'herd.jar'),'unexpected test mod')
    for label,relative in [('jar','mods/nano.jar'),('model','jepa/active.bin'),('server','server.jar')]:
        check(digest(path/relative)==meta[label], 'unexpected '+label)
    trace=path/'herd.json'
    raw=json.loads(trace.read_text())
    check(raw['mode']==mode and raw['seed']==seed,'wrong arm or seed')
    stats=dict(re.findall(r'(\w+)=(\S+)',raw['stats']))
    expected=dict(social=mode,rows='0',profile='FULL',workers='0',navigation='off',
                  spatial='off',failures='0',submitted='0',dropped='0')
    check(all(stats[k]==v for k,v in expected.items()) and int(stats['predictions'])>0
          and stats['model'].endswith('/planner'),'unexpected inference settings')
    inputs=[]
    rows=[]
    for lane in raw['lanes']:
        row=lane_result(lane)
        row['seed']=seed
        check(lane['side'] in (-1,1),'invalid mirror')
        inputs.append({k:lane[k] for k in ('test','side','x','y','z','start','preScans','visible',
                       'seesPeer','seesWolf','peerSeesWolf','relayVisible')})
        rows.append(row)
    check(len({s['id'] for l in raw['lanes'] for s in l['start']})==sum(len(l['start']) for l in raw['lanes']), 'reused identity')
    return dict(seed=seed,mode=mode,fixture=compact(inputs),trace=digest(trace),
                timing=timings(raw['ns']),predictions=int(stats['predictions']),results=rows)


def verify(report, jar_sha, model_sha):
    check(report['jar']==jar_sha and report['model']==model_sha,'JAR or weights changed')
    check(report['dev'] is False,'development worlds cannot certify release')
    check(report['driver']==digest(ROOT/'tools/herd_benchmark.py') and
          report['probe']==digest(ROOT/'tests/herd/HerdProbe.java'),'fixture implementation changed')
    seeds=SEEDS
    check(report['seeds']==seeds and report['modes']==list(MODES),'unexpected matrix')
    trials=report['trials']
    check([(r['seed'],r['mode']) for r in trials]==[(s,m) for s in seeds for m in MODES],'missing arm')
    check(len({t['trace'] for t in trials})==len(trials),'duplicate raw trace')
    check(len({t['fixture'] for t in trials})==len(seeds),'wrong fixture count')
    for seed in seeds:
        check(len({t['fixture'] for t in trials if t['seed']==seed})==1,'unpaired initial state')
    for trial in trials:
        check(all(re.fullmatch('[0-9a-f]{64}',trial[k]) for k in ('fixture','trace')),'invalid trace binding')
        rows=trial['results']
        check([(row['test'],row['side']) for row in rows]==LANES,'incomplete lane list')
        check(all(row['seed']==trial['seed'] for row in rows),'incorrect world')
        check(all(row['alarm'] is None for row in rows) or trial['mode']=='alarm','warning outside alarm arm')
        for r in rows:
            learned=trial['mode']!='off' and r['test'] not in ('forget','stranger')
            check(r['before']==(6 if learned else 0),'failed preconditioning')
            if r['test'] in CONTROL:
                check(r['alarm']!=1,'early false alarm')
            if r['test']=='forget' and trial['mode']!='off':
                check(list(r['contact'].values())==list(range(7))+[5,4,3,2,1,0], 'missing decay history')
            if r['test']=='reload':
                check(r['restored']==(6 if learned else 0),'reload mismatch')
            if r['test']=='blind':
                check(r['visible']==[], 'blind field shows the sender')
            if r['test']=='safe':
                check(r['alarm'] is None and r['flee'] is None,'unsafe response on empty field')
            if r['test']=='stranger':
                check(r['visible']==[1],'invalid stranger fixture')
            if r['test']=='pain':
                check(r['damage1']=='generic' and r['flee']==1,'pain stimulus absent')
            if r['test'] in CHOICE:
                check(set(r['visible'])=={1,2} and r['target'] in (1,2),'invalid choice')
            if r['test']=='relay':
                check(r['relayTick']==1 and r['relayGoal'] in ('EXPLORE','GROUP')
                      and r['relayBond']==r['relayStrength']==(6 if learned else 0)
                      and r['published'] is None and r['forwarded'] is None and r['lastAlarm']<=20
                      and r['active']==(trial['mode']=='alarm'),'invalid one-hop evidence')
                check(r['relayVisible']==[0], 'uncontrolled third cow')
            if r['test'] in RISK+('pulse','chase','relay','stranger','blind','pain'):
                check(r['peerScanned'] and r['directStimulus'] and r['peerDirect']==1 and not r['initialSight'],'unpaired encounter')
                if trial['mode']=='alarm':
                    check(r['publisher']==1,'missing wolf sighting')
            if r['alarm']==1:
                check(r['sender']==1 and r['flee']==1 and r['peerDirect']==1 and not r['initialSight'],'unsupported escape')
        check(trial['predictions']>0 and trial['timing']['steady']['n']==300
              and trial['timing']['exposure']['n']==80, 'missing runtime evidence')
    check(report['summary']==summary(trials),'stale herd summary')


def report(root):
    meta=json.loads((root/'run.json').read_text())
    check(digest(root/'nano.jar')==meta['jar'],'unexpected benchmark input')
    meta['modes']=list(MODES)
    trials=[read_trial(root/f'{seed}-{mode}',seed,mode,meta) for seed in meta['seeds'] for mode in MODES]
    meta.update(trials=trials,summary=summary(trials))
    if not meta['dev']:
        verify(meta,meta['jar'],meta['model'])
    return meta


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    evidence=report(args.root)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(evidence['summary'],indent=2))


if __name__=='__main__':
    main()
