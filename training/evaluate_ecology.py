"""Offline one-step diagnostics for a frozen planner and pinned ecology capture."""
import argparse
import json
from pathlib import Path

import torch

from tools import capture_ecology as capture
from training import ecology_data, readout
from training.model import JEPA


ACTIVE = capture.ROOT / 'server/jepa/active.bin'


def load_split(directory, split, info, version):
    seed = capture.SEEDS[split]
    path = directory / f'{split}.jep'
    if (info['recording'] != path.name or info['sha256'] != capture.digest(path)
            or info['log_sha256'] != capture.digest(directory / f'{split}.log')
            or info['seed'] != seed or info['ticks'] != capture.TICKS
            or info['model'] != f'{version}/planner' or info['dropped'] != 0
            or info['recorder_rows'] != info['rows'] or info['actors'] != capture.layout(split)):
        raise ValueError(f'{split}: capture or protocol mismatch')
    for name, actor in info['actors'].items():
        first, last = info['initial'][name], info['final'][name]
        if (first['lineage'] != actor['uuid'] or last['lineage'] != actor['uuid']
                or first['id'] != last['id'] or first['source_id'] != str(actor['source'])
                or last['source_id'] != first['source_id']):
            raise ValueError(f'{split}: changed {name} identity')
    summary = ecology_data.summarize(path, seed)
    if any(info[k] != v for k, v in summary.items()):
        raise ValueError(f'{split}: recording summary mismatch')
    runs = ecology_data.load(path, seed)
    if capture.digest(path) != info['sha256']:
        raise ValueError(f'{split}: recording changed during validation')
    # Each row already contains a complete five-tick transition. There is no
    # rollout, and no target is constructed from a subsequent row.
    return {name: torch.cat([torch.from_numpy(run) for run in parts])
            for name, parts in runs.items()}


@torch.inference_mode()
def evaluate(manifest, manifest_sha256, jar):
    if capture.digest(manifest) != manifest_sha256:
        raise ValueError('manifest digest mismatch')
    meta = json.loads(manifest.read_text())
    files = dict(jar=jar, model=ACTIVE, server=capture.ROOT / 'server/server.jar',
                 collector=Path(capture.__file__), validator=Path(ecology_data.__file__))
    if meta['sha256'] != {name: capture.digest(path) for name, path in files.items()}:
        raise ValueError('runtime, collector, validator or active model changed')
    splits = meta['splits']
    if (meta['protocol'] != 'ecology-feeding-v1' or splits.keys() != capture.SEEDS.keys()
            or len({s['seed'] for s in splits.values()}) != 3
            or {p.stem for p in manifest.parent.glob('*.jep')} != set(splits)):
        raise ValueError('expected distinct train, valid and test captures')
    model, version = JEPA.read(ACTIVE)
    if model.head is None:
        raise ValueError('active planner readout required')
    model.eval()
    data = {split: load_split(manifest.parent, split, info, version)
            for split, info in splits.items()}
    baseline, scores = {}, {'valid': {}, 'test': {}}
    for name, train in data['train'].items():
        injury, distance = readout.labels(train)
        constant = float(injury.mean()), float(distance.mean())
        baseline[name] = dict(rows=len(train), damage_events=int(injury.sum()),
                              risk=constant[0], clearance_blocks=12 * constant[1])
        for split, results in scores.items():
            results[name] = readout.metrics(model, data[split][name], constant)
    if capture.digest(ACTIVE) != meta['sha256']['model'] or capture.digest(manifest) != manifest_sha256:
        raise ValueError('active model or manifest changed during evaluation')
    return dict(protocol=meta['protocol'], manifest_sha256=manifest_sha256, sha256=meta['sha256'],
                version=version, seeds=capture.SEEDS, horizon_ticks=5,
                baseline='Per-species training means', train=baseline, scores=scores,
                units=dict(clearance_mae='blocks', constant_clearance_mae='blocks'),
                trained=False, promotion_eligible=False,
                limitations=['One feeding episode per seed, with correlated transitions.',
                             'Injury sensitivity cannot be estimated in cells without damage events.',
                             'Offline predictions do not establish a behavioral benefit.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    report = evaluate(args.manifest, args.manifest_sha256, args.jar)
    text = json.dumps(report, indent=2, allow_nan=False)
    with args.output.open('x') as handle:
        handle.write(text + '\n')
    print(args.output)


if __name__ == '__main__':
    main()
