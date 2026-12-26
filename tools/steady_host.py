"""Sample aggregate Linux CPU activity by wall-clock second, with no server.

This optional diagnostic neither starts the benchmark nor affects its score.
Run after stopping test servers. No process names or individual tasks are read.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time


def cpu_counts(line):
    # guest and guest_nice are already included in user and nice.
    counts = [int(value) for value in line.split()[1:9]]
    return sum(counts), counts[3]+counts[4]


def sample(selected=()):
    with Path('/proc/stat').open() as f:
        overall = cpu_counts(f.readline())
        if selected:
            rows = []
            for line in f:
                if not line.startswith('cpu'):
                    break
                if int(line.split()[0][3:]) in selected:
                    rows.append(cpu_counts(line))
            if len(rows) != len(selected):
                raise ValueError('CPU mask changed or unavailable')
            subset = tuple(map(sum, zip(*rows)))
    now = (time.time_ns(), time.monotonic_ns())
    return (*now, *overall, *subset) if selected else (*now, *overall)


def number(path):
    try:
        return int(path.read_text())
    except (OSError, ValueError):
        return None


class Hardware:
    """Read only package sensors and CPU policy. Missing values stay unknown."""
    def __init__(self, selected, sys=Path('/sys')):
        root = sys/'devices/system/cpu'
        self.limit = root/'intel_pstate/max_perf_pct'
        self.freq = []
        self.throttle = {}
        self.sensors = {}
        for cpu in sorted(selected):
            folder = root/f'cpu{cpu}'
            self.freq.append(folder/'cpufreq/scaling_cur_freq')
            package = number(folder/'topology/physical_package_id')
            if package is not None:
                # Each logical CPU exposes the same per-package counter.
                self.throttle.setdefault(package, folder/'thermal_throttle/package_throttle_total_time_ms')
        for label in sorted((sys/'class/hwmon').glob('hwmon*/temp*_label')):
            try:
                name = label.read_text().strip()
            except OSError:
                continue
            for package in self.throttle:
                if name == f'Package id {package}':
                    self.sensors[package] = label

    def read(self):
        def sensor(package, key):
            label = self.sensors.get(package)
            if label:
                return number(label.with_name(label.name.replace('label', key)))
        return dict(limit_pct=number(self.limit), freq_khz=[number(f) for f in self.freq],
                    packages={str(p):dict(temp_mc=sensor(p,'input'), crit_mc=sensor(p,'crit'),
                                          alarm=sensor(p,'crit_alarm'), throttle_ms=number(path))
                              for p,path in self.throttle.items()})


def hardware_summary(readings):
    result = {}
    for package in readings[0]['packages']:
        rows = [r['packages'][package] for r in readings]
        times = [r['throttle_ms'] for r in rows]
        valid = None not in times and all(a <= b for a,b in zip(times,times[1:]))
        temperatures = [r['temp_mc'] for r in rows]
        thresholds = [r['crit_mc'] for r in rows]
        alarms = [r['alarm'] for r in rows]
        result[package] = dict(
            throttle_delta_ms=times[-1]-times[0] if valid else None,
            max_temp_mc=max(temperatures) if None not in temperatures else None,
            critical_samples=sum(t >= c for t,c in zip(temperatures,thresholds))
                if None not in temperatures and None not in thresholds else None,
            alarm_samples=sum(bool(v) for v in alarms) if None not in alarms else None)
    return result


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
    parser.add_argument('--details', action='store_true',
                        help='Also sample the inherited CPU mask, frequency and package counters')
    args = parser.parse_args()
    selected = os.sched_getaffinity(0) if args.details else set()
    if selected:
        hardware = Hardware(selected)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open('x') as out:
        samples = [sample(selected)]
        if selected:
            readings = [hardware.read()]
        for i in range(1, 181):
            time.sleep(max(0, i-(time.monotonic_ns()-samples[0][1])/1e9))
            samples.append(sample(selected))
            if selected:
                readings.append(hardware.read())
        totals = [row[:4] for row in samples]
        result = dict(columns=['wall_ns','monotonic_ns','total','idle_plus_iowait'],
                      samples=totals, phases=summarize(totals))
        if selected:
            subset = [row[:2]+row[4:] for row in samples]
            result['details'] = dict(
                cpus=sorted(selected), samples=subset, phases=summarize(subset),
                windows=[dict(overall=summarize(totals[i:i+61]), selected=summarize(subset[i:i+61]))
                         for i in range(0,180,60)],
                readings=readings, packages=hardware_summary(readings))
        json.dump(result, out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    main()
