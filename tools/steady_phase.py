"""Describe clock-time clustering of slow ticks without filtering or rescoring."""
import argparse
from datetime import time
import json
from pathlib import Path

if __package__:
    from .steady_report import NS, read, require
else:
    from steady_report import NS, read, require


def seconds(text):
    t = time.fromisoformat(text)
    return (t.hour * 60 + t.minute) * 60 + t.second


def bins(window, clock, offset):
    # Log timestamps have whole-second resolution. Compare both ends of
    # that second. Attach each tick to its completion, matching the TPS gate.
    start = seconds(clock['request'])
    times, durations = window['end_ns'], window['full_ns']
    require(len(times) == len(durations) > 1, 'misaligned timing arrays')
    duration = (times[-1] - times[0]) / NS
    require(abs((seconds(clock['done']) - start) % 86400 - duration) < 2, 'clock discontinuity')
    groups = [dict(ticks=0, slow=0, total_ns=0) for _ in range(12)]
    for i in range(1, len(times)):
        require(times[i] > times[i-1] and durations[i] > 0, 'invalid tick')
        second = (start + offset + (times[i] - times[0]) // NS) % 60
        row = groups[second // 5]
        row['ticks'] += 1
        row['slow'] += int(durations[i] > 50_000_000)
        row['total_ns'] += durations[i]
    return groups


def summarize(directory):
    clocks = read(directory / 'clock.json')
    result = {}
    for role in ('control', 'candidate'):
        data = []
        for i in range(1, 4):
            label = f'{role}{i}'
            run = read(directory / f'{label}.json.gz')
            require(run['label'] == label, 'wrong label')
            data.append((run['steady'], clocks[label]))
        for offset in (0, 1):
            trials = [bins(w, c, offset) for w, c in data]
            merged = [{key: sum(row[key] for row in column) for key in column[0]}
                      for column in zip(*trials, strict=True)]
            result[f'{role}_offset_{offset}s'] = dict(
                first_20s_slow=sum(row['slow'] for row in merged[:4]),
                slow=sum(row['slow'] for row in merged),
                ticks=sum(row['ticks'] for row in merged), five_second_bins=merged)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    print(json.dumps(summarize(parser.parse_args().directory), indent=2))
