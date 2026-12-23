"""Offline v0.8 experiment on the verified six-actor v0.7.10 export."""
import argparse
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
import torch

from tools import species_dataset as dataset
from tools.capture_species import SOURCES

# The existing training scripts import their siblings as top-level modules.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'training'))
from data import ROW
from model import JEPA, evaluate, fit
from readout import decode, fit_head, labels
from train import passes

REFERENCE = ROOT / 'docs/benchmarks/v0710/manifest.json'
ACTIVE = ROOT / 'server/jepa/active.bin'
HORIZONS = (1, 3, 5)
MOTION = {'bat': 'flight', 'slime': 'jump'}
SEED = 2071
EPOCHS = 50


def load_split(folder, split, info, active_sha):
    """Keep file order within each actor. Never join different scene recordings."""
    if (info['plan'] != dataset.protocol(split) or
            info['hashes']['jepa/active.bin'] != active_sha or
            [s['scene'] for s in info['sessions']] != list(dataset.SCENES)):
        raise ValueError(f'{split}: protocol or model mismatch')
    directory = folder / split
    if {p.stem for p in directory.glob('*.jep')} != set(dataset.SCENES):
        raise ValueError(f'{split}: missing or extra session')
    series = {}
    for session in info['sessions']:
        scene = session['scene']
        path = directory / (scene + '.jep')
        if dataset.recording(path, dataset.SEEDS[split], scene) != session:
            raise ValueError(f'{split}/{scene}: manifest mismatch')
        records = np.frombuffer(path.read_bytes(), dtype=ROW, offset=4)
        for code, name in SOURCES.items():
            values = records['values'][records['player'] == code]
            series[name, scene] = torch.from_numpy(values.astype('f4'))
    return series


def windows(rows, steps):
    """Accept only consecutive same-actor records with exactly matching endpoints."""
    if len(rows) < steps:
        return rows.new_empty((0, steps, rows.shape[1]))
    chunks = rows.unfold(0, steps, 1).transpose(1, 2)
    bits = chunks.view(torch.int32)
    consecutive = bits[:, :-1, 144:] == bits[:, 1:, :128]
    return chunks[consecutive.all(dim=(1, 2))]


@torch.no_grad()
def rollout(net, sequences):
    z = net.encoder(sequences[:, 0, :128])
    for action in sequences[:, :, 128:144].unbind(1):
        z = net.predictor(torch.cat((z, action), 1))
    return decode(net, z)


def scores(estimate, truth):
    risk, front = estimate.T
    damage, distance = truth
    return dict(brier=float((risk - damage).square().mean()),
                front_mae_blocks=float((front - distance).abs().mean() * 12))


def compare(sequences, active, candidate, base):
    # Each readout predicts just the terminal transition, never cumulative risk.
    n = len(sequences)
    truth = labels(sequences[:, -1])
    events = int(truth[0].sum())
    enough = min(events, n - events) >= dataset.MINIMUM
    result = dict(n=n, damage_events=events, sufficient=enough)
    if not n:
        return dict(**result, active=None, candidate=None, constant=None, passed=False)
    old = scores(rollout(active, sequences), truth)
    new = scores(rollout(candidate, sequences), truth)
    constant = scores(torch.tensor(base).expand(n, 2), truth)
    passed = enough and all(new[k] <= old[k] and new[k] < constant[k] for k in new)
    return dict(**result, active=old, candidate=new, constant=constant, passed=passed)


def evaluate_split(series, train, active, candidate, base):
    rows = torch.cat(list(series.values()))
    latent = evaluate(candidate, train, rows)
    latent['active'] = evaluate(active, train, rows)['model']
    latent['passed'] = passes(latent) and latent['model']['mse'] <= latent['active']['mse']
    cells = []
    for species in SOURCES.values():
        for terrain in ('flat', 'obstacles'):
            for steps in HORIZONS:
                sequences = torch.cat([windows(series[species, terrain + suffix], steps)
                                       for suffix in ('-control', '-damage')])
                cells.append(dict(species=species, motion=MOTION.get(species, 'ground'),
                                  terrain=terrain, steps=steps,
                                  **compare(sequences, active, candidate, base)))
    by_species = {name: all(c['passed'] for c in cells if c['species'] == name)
                  for name in SOURCES.values()}
    return dict(latent=latent, cells=cells, species_passed=by_species,
                passed=latent['passed'] and all(by_species.values()))


def overlap(earlier, later):
    # Counts are later rows having any earlier match, ignoring seed and source.
    def matches(width):
        seen = {row[:width].tobytes() for row in earlier.numpy()}
        return sum(row[:width].tobytes() in seen for row in later.numpy())
    return dict(n=len(later), observation=matches(128), transition=matches(272))


@torch.no_grad()
def parity(net, test):
    x, a, _ = test.split([128, 16, 128], 1)
    pred = net(x, a)
    return torch.cat((x, a, pred, decode(net, pred)), 1).numpy().astype('>f4').tobytes()


def run(folder, out):
    out = out.resolve()
    if not out.is_relative_to(ROOT / 'build'):
        raise ValueError('offline output must be in build/')
    for name in ('candidate.bin', 'candidate.parity', 'report.json'):
        if (out / name).exists():
            raise FileExistsError(out / name)
    torch.set_num_threads(1)
    torch.manual_seed(SEED)
    manifest = folder / 'manifest.json'
    if dataset.sha(manifest) != dataset.sha(REFERENCE):
        raise ValueError('expected the verified v0.7.10 manifest')
    inputs = json.loads(manifest.read_text())
    active_sha = dataset.sha(ACTIVE)
    active, previous = JEPA.read(ACTIVE)
    if active.head is None:
        raise ValueError('need an active NAN2 model')
    splits = inputs['splits']
    training = load_split(folder, 'train', splits['train'], active_sha)
    validation = load_split(folder, 'valid', splits['valid'], active_sha)
    train = torch.cat(list(training.values()))
    valid = torch.cat(list(validation.values()))
    net, epoch = fit(copy.deepcopy(active), train, valid, EPOCHS)
    base = fit_head(net, train)
    version = int.from_bytes(sha256(net.binary(0)[16:]).digest()[:8], 'big') >> 1
    payload = net.binary(version)
    # Freeze the candidate before loading a single test transition.
    final = load_split(folder, 'test', splits['test'], active_sha)
    test = torch.cat(list(final.values()))
    fixture = parity(net, test)
    report = dict(version=version, previous=previous, active_sha256=active_sha,
                  candidate_sha256=sha256(payload).hexdigest(),
                  parity_sha256=sha256(fixture).hexdigest(), manifest_sha256=dataset.sha(manifest),
                  torch=str(torch.__version__), seed=SEED, epoch=epoch, max_epochs=EPOCHS,
                  worlds=dataset.SEEDS, reserved=dataset.RESERVED, minimum=dataset.MINIMUM,
                  rows=dict(train=len(train), valid=len(valid), test=len(test)),
                  overlap=dict(train_valid=overlap(train, valid), train_test=overlap(train, test),
                               valid_test=overlap(valid, test)),
                  valid=evaluate_split(validation, train, active, net, base),
                  test=evaluate_split(final, train, active, net, base),
                  approved=False, purpose='offline comparison only')
    report['offline_passed'] = report['valid']['passed'] and report['test']['passed']
    data = json.dumps(report, indent=2, allow_nan=False) + '\n'
    out.mkdir(parents=True, exist_ok=True)
    for name, content in [('candidate.bin', payload), ('candidate.parity', fixture),
                          ('report.json', data.encode())]:
        with (out / name).open('xb') as handle:
            handle.write(content)
    print(f"version={version} epoch={epoch} offline_passed={report['offline_passed']} "
          f"approved=false report={out / 'report.json'}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    run(args.dataset, args.out)
