"""Post-freeze statistics for the fixed v083 model, without fitting or selecting a checkpoint."""
import argparse
import json
from pathlib import Path
import subprocess

import torch

from training import exposure as study
from training import banks, species as s

CONDITIONS = study.CONDITIONS
split_condition = study.split_condition
sequences = study.sequences
require = study.require
sha = study.protocol.old.sha


def alarms(risk, truth, threshold=.5):
    positive = truth.bool()
    predicted = risk >= threshold
    return dict(cutoff=threshold, positives=int(positive.sum()), negatives=int((~positive).sum()),
                false_positives=int((predicted & ~positive).sum()), false_negatives=int((~predicted & positive).sum()))


def risk_summary(series, models):
    # Descriptive counts only. The default 0.5 split plays no role in selecting a checkpoint.
    summary = {}
    for condition in CONDITIONS:
        subset = series if condition == 'paired' else split_condition(series, condition)
        windows = [sequences(subset, steps) for steps in s.HORIZONS]
        events = [s.labels(batch[:, -1])[0] for batch in windows]
        summary[condition] = {}
        for name, model in models.items():
            scores = [s.rollout(model, batch)[:, 0] for batch in windows]
            metrics = {}
            for key, risk, truth in zip((*s.HORIZONS, 'combined'), scores + [torch.cat(scores)],
                                        events + [torch.cat(events)]):
                metrics[key] = dict(brier=float((risk - truth).square().mean()), **alarms(risk, truth))
            summary[condition][name] = metrics
    return summary


def java_version_line(lines):
    for line in lines:
        if line.startswith(('openjdk version "', 'java version "')):
            return line
    raise ValueError('missing Java version string')


def java_identity(java):
    lines = subprocess.check_output([java, '-version'], stderr=subprocess.STDOUT, text=True).splitlines()
    return java_version_line(lines)


@torch.no_grad()
def publish(folder, output, active_path, previous_path, destination):
    """Verify the exact frozen model and fixture identities before supplementing its evaluation."""
    torch.set_num_threads(1)
    destination = destination.resolve()
    require(destination.is_relative_to(study.protocol.ROOT.resolve()) and not destination.exists(),
            'use a fresh exposure083 metrics folder')
    report = json.loads((output / 'report.json').read_text())
    selection = json.loads((output / 'selection.json').read_text())
    parity = json.loads((output / 'parity.json').read_text())
    require(report.items() >= selection.items(), 'changed selection record')
    require(all(sha(s.ROOT / name) == digest for name, digest in selection['implementation_sha256'].items()),
            'unexpected fitting code')
    require(parity['candidate_sha256'] == selection['candidate_sha256']
            and parity['fixtures'] == report['fixtures']
            and all(sha(output / k) == v for k, v in report['fixtures'].items()), 'parity fixture mismatch')
    models = {}
    for name, path in [('active', active_path), ('v082', previous_path), ('candidate', output / 'candidate.bin')]:
        require(sha(path) == selection[f'{name}_sha256'], f'{name}: model mismatch')
        models[name], _ = s.JEPA.read(path)
    meta, digest = banks.read_manifest(folder, study.REFERENCE)
    require(digest == report['manifests']['v083'], 'exposure manifest mismatch')
    for split in ('valid', 'test'):
        series = study.load(folder, meta, split, selection['active_sha256'])
        risk = risk_summary(series, models)
        for condition, scores in risk.items():
            for name, steps in scores.items():
                for horizon in s.HORIZONS:
                    original = report[split]['aggregate'][condition][str(horizon)]
                    metrics = steps[horizon]
                    require(metrics['positives'] == original['damage_events']
                            and metrics['negatives'] + metrics['positives'] == original['n']
                            and metrics['brier'] == original[name]['brier'],
                            f'{split}/{condition}/{name}/{horizon}: changed prediction or split')
        report[split]['risk'] = risk
    report['metrics_sha256'] = sha(Path(__file__))
    parity['java'] = java_identity(s.ROOT / 'tools/jdk/bin/java')
    destination.mkdir(parents=True)
    banks.write_report(destination / 'training.json', report)
    banks.write_report(destination / 'parity.json', parity)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--active', type=Path, required=True)
    parser.add_argument('--v082', type=Path, required=True)
    args = parser.parse_args()
    publish(args.folder, args.output, args.active, args.v082, args.destination)
