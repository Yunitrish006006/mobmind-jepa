"""Train a pulse-free NAN2 candidate and evaluate on separately seeded bank pairs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
import torch

from tools import habitat_export, habitats
from training import habitats as habitat_training, multistep, species

SPLITS = dict(train=[38201, 38202], valid=[38203], test=[38204])
RESERVED = 38205
REFERENCE = species.ROOT / 'docs/benchmarks/v082/manifest.json'
HISTORY_REFERENCE = species.ROOT / 'docs/benchmarks/v081/manifest.json'
HISTORY_CHECKPOINT_SHA = 'd710477785814dd283460b639f62e641608a0dc4d8c4fcc0815c90a81e886e52'
HISTORY_SCENES = [scene for scene in habitats.SCENES if not scene.endswith('-pulse')]
MINIMUM = species.dataset.MINIMUM
METRICS = ('brier', 'front_mae_blocks')


def read_manifest(folder, reference):
    payload = (folder / 'manifest.json').read_bytes()
    habitats.require(payload == reference.read_bytes(), 'manifest differs from benchmark')
    return json.loads(payload), sha256(payload).hexdigest()


def bank_layouts(meta):
    habitats.require(meta['splits'] == SPLITS and meta['reserved'] == RESERVED,
                     'incorrect bank split or reserved world')
    expected_seeds = [seed for seeds in SPLITS.values() for seed in seeds]
    habitats.require([w['seed'] for w in meta['worlds']] == expected_seeds,
                     'incorrect bank worlds')
    scenes = meta['scenes']
    habitats.require(all(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*-(?:safe|contact)', scene)
                         for scene in scenes), 'unexpected bank scene')
    layouts = sorted({scene.rsplit('-', 1)[0] for scene in scenes})
    pairs = {f'{layout}-{condition}' for layout in layouts for condition in ('safe', 'contact')}
    habitats.require(bool(layouts) and len(scenes) == len(pairs) and set(scenes) == pairs,
                     'expected exactly one safe and one contact scene per layout')
    return layouts


def load_bank_split(folder, meta, split, active_sha):
    series = {}
    for world in meta['worlds']:
        seed = world['seed']
        if seed not in SPLITS[split]:
            continue
        directory = folder / str(seed)
        habitats.require(world['runtime'] == meta['worlds'][0]['runtime'] and
                         world['runtime']['jepa/active.bin'] == active_sha and
                         world['players'] == world['dropped'] == 0, f'{seed}: changed runtime or capture')
        sessions = world['sessions']
        habitats.require([row['scene'] for row in sessions] == meta['scenes'] and
                         sum(row['rows'] for row in sessions) == world['rows'] and
                         {p.stem for p in directory.glob('*.jep')} == set(meta['scenes']),
                         f'{seed}: incomplete bank scene set')
        for session in sessions:
            scene = session['scene']
            path = directory / f'{scene}.jep'
            counts = habitats.cap.summarize(path, seed)
            habitats.require(habitat_export.sha(path) == session['sha256'] and
                             counts['rows'] == session['rows'] and
                             all(all(session['sources'][name][k] == v for k, v in recorded.items())
                                 for name, recorded in counts['sources'].items()) and
                             set(session['sources']) == set(counts['sources']),
                             f'{seed}/{scene}: bank recording differs from manifest')
            append_session(series, path, seed, scene)
    return series


def load_history_split(folder, meta, split, active_sha):
    if split not in ('train', 'valid'):
        raise ValueError('only the historical train and valid worlds are eligible')
    series = {}
    for world in meta['worlds']:
        seed = world['seed']
        if seed not in habitats.SPLITS[split]:
            continue
        habitats.require(world['runtime']['jepa/active.bin'] == active_sha and
                         world['players'] == world['dropped'] == 0, f'{seed}: changed historical runtime')
        sessions = [row for row in world['sessions'] if row['scene'] in HISTORY_SCENES]
        habitats.require([row['scene'] for row in sessions] == HISTORY_SCENES,
                         f'{seed}: incomplete historical scene set')
        for session in sessions:
            scene = session['scene']
            path = folder / str(seed) / f'{scene}.jep'
            recorded = habitat_export.recording(path, seed, scene)
            habitats.require(dict(recorded, lost=session['lost']) == session,
                             f'{seed}/{scene}: historical recording differs from manifest')
            append_session(series, path, seed, scene)
    return series


def append_session(series, path, seed, scene):
    records = np.frombuffer(path.read_bytes(), dtype=species.ROW, offset=4)
    for code, name in species.SOURCES.items():
        values = records['values'][records['player'] == code]
        series[name, (seed, scene)] = torch.from_numpy(values.astype('f4'))


def groups(series, name, layout, condition, steps):
    windows = []
    for (actor, (_, scene)), rows in series.items():
        bank, kind = scene.rsplit('-', 1)
        if actor == name and (layout is None or bank == layout) and (condition == 'paired' or kind == condition):
            windows.append(species.windows(rows, steps))
    return torch.cat(windows) if windows else torch.empty((0, steps, 272))


def compare(sequences, active, candidate, history, base):
    outcome = species.compare(sequences, active, candidate, base)
    n = outcome['n']
    baseline = species.scores(species.rollout(history, sequences),
                              species.labels(sequences[:, -1])) if n else None
    return dict(**outcome, v081=baseline, no_damage=n - outcome['damage_events'])


def summarize(cells):
    measured = [cell for cell in cells if cell['n']]
    transitions = [cell for cell in measured if cell['steps'] == 1]
    return dict(
        cells=len(cells),
        passed=sum(cell['passed'] for cell in cells),
        insufficient=sum(not cell['sufficient'] for cell in cells),
        sufficient_failed=sum(cell['sufficient'] and not cell['passed'] for cell in cells),
        one_step=dict(rows=sum(cell['n'] for cell in transitions),
                      damage_events=sum(cell['damage_events'] for cell in transitions)),
        regressions={
            reference: {metric: sum(cell['candidate'][metric] > cell[reference][metric] for cell in measured)
                        for metric in METRICS}
            for reference in ('active', 'v081', 'constant')
        },
    )


def evaluate(series, layouts, train, active, candidate, history, base):
    rows = torch.cat(list(series.values()))
    latent = species.evaluate(candidate, train, rows)
    latent['active'] = species.evaluate(active, train, rows)['model']
    latent['v081'] = species.evaluate(history, train, rows)['model']
    latent['passed'] = species.passes(latent) and latent['model']['mse'] <= latent['active']['mse']
    cells = [
        dict(layout=layout, source=condition, species=name, steps=steps,
             motion=species.MOTION.get(name, 'ground'),
             **compare(groups(series, name, layout, condition, steps), active, candidate, history, base))
        for layout in (*layouts, None)
        for condition in ('paired', 'safe', 'contact')
        for name in species.SOURCES.values()
        for steps in species.HORIZONS
    ]
    summary = {
        scope: {condition: summarize([cell for cell in cells if cell['source'] == condition and
                                       (cell['layout'] is None) == pooled])
                for condition in ('paired', 'safe', 'contact')}
        for scope, pooled in (('by_layout', False), ('pooled', True))
    }
    paired = summary['by_layout']['paired']
    return dict(latent=latent, cells=cells, summary=summary,
                passed=latent['passed'] and paired['passed'] == paired['cells'])


def write_report(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')


def run(folder, history_folder, out, active_path, history_path, epochs):
    out = out.resolve()
    habitats.require(out.is_relative_to(habitats.BUILD) and not out.exists(),
                     'choose an unused output under build/')
    torch.set_num_threads(1)
    torch.manual_seed(species.SEED)
    meta, manifest_sha = read_manifest(folder, REFERENCE)
    history_meta, history_manifest_sha = read_manifest(history_folder, HISTORY_REFERENCE)
    layouts = bank_layouts(meta)
    active_sha = habitat_export.sha(active_path)
    history_sha = habitat_export.sha(history_path)
    habitats.require(history_sha == HISTORY_CHECKPOINT_SHA, 'use the frozen v0.8.1 candidate')
    active, active_version = species.JEPA.read(active_path)
    history, history_version = species.JEPA.read(history_path)
    habitats.require(active.head is not None and history.head is not None, 'need NAN2 controls')

    historical = {split: load_history_split(history_folder, history_meta, split, active_sha)
                  for split in ('train', 'valid')}
    banks = {split: load_bank_split(folder, meta, split, active_sha) for split in ('train', 'valid')}
    training = historical['train'] | banks['train']
    validation = historical['valid'] | banks['valid']
    print('Verified train and validation worlds', flush=True)
    net, epoch, base = multistep.fit(active, training, validation, epochs)
    version = int.from_bytes(sha256(net.binary(0)[16:]).digest()[:8], 'big') >> 1
    payload = net.binary(version)
    out.mkdir(parents=True)
    checkpoint = out / 'candidate.bin'
    checkpoint.write_bytes(payload)
    candidate, frozen_version = species.JEPA.read(checkpoint)
    habitats.require(frozen_version == version and version not in (active_version, history_version),
                     'wrong candidate version')
    report = dict(
        version=version, previous=active_version, v081_version=history_version, seed=species.SEED,
        torch=str(torch.__version__), worlds=SPLITS, reserved=RESERVED, layouts=layouts,
        history_worlds={split: habitats.SPLITS[split] for split in ('train', 'valid')},
        history_scenes=HISTORY_SCENES, active_sha256=active_sha, v081_sha256=history_sha,
        manifest_sha256=manifest_sha, history_manifest_sha256=history_manifest_sha,
        candidate_sha256=sha256(payload).hexdigest(), epoch=epoch, max_epochs=epochs,
        rows={split: dict(v081=sum(map(len, historical[split].values())),
                          v082=sum(map(len, banks[split].values()))) for split in ('train', 'valid')},
        damage_events={
            split: {release: sum(int(species.labels(rows)[0].sum()) for rows in parts[split].values())
                    for release, parts in (('v081', historical), ('v082', banks))}
            for split in ('train', 'valid')
        },
        minimum=MINIMUM, constant=dict(damage=base[0], front_normalized=base[1]), approved=False,
    )
    write_report(out / 'selection.json', report)
    print(f'Frozen {version} epoch {epoch}', flush=True)

    final = load_bank_split(folder, meta, 'test', active_sha)
    train = torch.cat(list(training.values()))
    valid = torch.cat(list(banks['valid'].values()))
    test = torch.cat(list(final.values()))
    fixtures = {'candidate.parity': species.parity(candidate, test),
                'rollout.parity': habitat_training.rollout_bytes(candidate, final)}
    for name, fixture in fixtures.items():
        (out / name).write_bytes(fixture)
    report['fixtures'] = {name: sha256(fixture).hexdigest() for name, fixture in fixtures.items()}
    report['rows']['test'] = dict(v082=len(test))
    report['damage_events']['test'] = dict(v082=int(species.labels(test)[0].sum()))
    report['overlap'] = dict(train_valid=species.overlap(train, valid), train_test=species.overlap(train, test),
                             valid_test=species.overlap(torch.cat(list(validation.values())), test))
    report['valid'] = evaluate(banks['valid'], layouts, train, active, candidate, history, base)
    report['test'] = evaluate(final, layouts, train, active, candidate, history, base)
    report['offline_passed'] = report['valid']['passed'] and report['test']['passed']
    write_report(out / 'report.json', report)
    for split in ('valid', 'test'):
        print(split, report[split]['summary']['by_layout'], flush=True)
    print('offline_passed', report['offline_passed'], 'approved', report['approved'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('history_folder', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--active', type=Path, required=True)
    parser.add_argument('--v081', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=species.EPOCHS)
    args = parser.parse_args()
    run(args.folder, args.history_folder, args.out, args.active, args.v081, args.epochs)
