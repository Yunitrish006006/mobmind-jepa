"""Summarize the four paired movement probes without mixing CPU and elapsed time."""
import argparse
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import mean, median


def summarize(windows):
    modes = [w['mode'] for w in windows]
    if modes != ['off', 'on', 'on', 'off'] * 2:
        raise ValueError('expected four balanced pairs with warmup removed')
    values = []
    for w in windows:
        t = w['ticks']
        for key in ('cpuNs', 'bytes', 'wallNs'):
            if len(t[key]) != 110 or any(x <= 0 or not isfinite(x) for x in t[key]):
                raise ValueError('invalid tick data')
        wall = sorted(t['wallNs'])
        values.append(dict(cpu_ms=mean(t['cpuNs']), allocated_MB=mean(t['bytes']),
                           elapsed_ms=mean(wall), p95_ms=wall[ceil(.95*len(wall))-1],
                           p99_ms=wall[ceil(.99*len(wall))-1]))
    result = {}
    for field in values[0]:
        pairs = [{modes[i]: values[i][field]/1e6 for i in (j, j+1)}
                 for j in range(0, len(values), 2)]
        off, on = (median(p[m] for p in pairs) for m in ('off','on'))
        result[field] = dict(off=round(off, 3), on=round(on, 3),
                             change_percent=round(100*(on/off-1), 2),
                             lower_pairs=sum(p['on'] < p['off'] for p in pairs))
    return result


def report(data):
    components = data['components']
    if data['feature'] != 'movement' or set(components) != {'support','contact','spatial','search'}:
        raise ValueError('expected a complete movement probe')
    if data['geometry'] != 5145 or min(data[k] for k in ('checked','support_checked','contact_checked')) <= 0:
        raise ValueError('missing movement checks')
    if len({arm['model_sha256'] for arm in components.values()}) != 1:
        raise ValueError('mixed model versions')
    summary = {}
    for name, arm in components.items():
        if arm['actors'] != 1000 or arm['memory'] != 'adaptive':
            raise ValueError('unexpected population or memory mode')
        for w in arm['windows']:
            d = w['delta']
            if any(d[k] for k in ('floor_mismatch','spatial_mismatch','spatial_fallback')):
                raise ValueError('unexpected mismatch or fallback')
            key = dict(spatial='section_hits',search='path_column_hits').get(name, name+'_hits')
            if (d[key] > 0) != (w['mode']=='on') or min(d['nav_paths'],d['predictions']) <= 0:
                raise ValueError('incorrect treatment or inactive window')
        summary[name] = summarize(arm['windows'])
    return dict(jar_sha256=data['jar_sha256'], order=list(components), components=summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('probe', type=Path)
    print(json.dumps(report(json.loads(parser.parse_args().probe.read_text())), indent=2))
