"""Sample aggregate Linux CPU activity by wall-clock second, with no server.

This optional diagnostic neither starts the benchmark nor affects its score.
Run after stopping test servers. No process names or individual tasks are read.
"""
import argparse
import json
from pathlib import Path
import statistics
import time


def sample():
    # user, nice, system, idle, iowait, irq, softirq, steal. The later guest
    # fields already contribute to the user and nice times.
    with Path('/proc/stat').open() as f:
        counters = [int(value) for value in f.readline().split()[1:9]]
    return (time.time_ns(), time.monotonic_ns(), sum(counters), counters[3]+counters[4])


def summarize(samples):
    groups = [[], [], []]
    for (wall, t, total, idle), (end, stop, total2, idle2) in zip(samples, samples[1:]):
        if not (0 < stop-t < 2_000_000_000 and
                abs((end-wall)-(stop-t)) < 100_000_000 and 0 <= idle2-idle <= total2-total
                and total2 > total):
            raise ValueError('invalid clock or CPU counter interval')
        groups[(wall // 1_000_000_000) % 60 // 20].append(100*(1-(idle2-idle)/(total2-total)))
    if not all(groups):
        raise ValueError('missing clock phase')
    return [dict(start_second=i*20, samples=len(rows), mean_busy_pct=statistics.mean(rows),
                 median_busy_pct=statistics.median(rows)) for i, rows in enumerate(groups)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open('x') as out:
        samples = [sample()]
        for i in range(1, 181):
            time.sleep(max(0, i-(time.monotonic_ns()-samples[0][1])/1e9))
            samples.append(sample())
        json.dump(dict(columns=['wall_ns','monotonic_ns','total','idle_plus_iowait'],
                       samples=samples, phases=summarize(samples)), out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    main()
