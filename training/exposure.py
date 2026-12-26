"""Fit NAN2 readouts for timed exposure without letting scene metadata enter the model."""
import argparse
import copy
import hashlib
from pathlib import Path
import subprocess

import torch

from tools import exposure as protocol
from training import banks, habitats, species as s

require = protocol.require
ROOT = s.ROOT
REFERENCE = ROOT / 'docs/benchmarks/v083/manifest.json'
PREVIOUS = '7d3811c12b1ed34fd653ec162311c36323ecbf84f21cd1f56e4d9d4ec4adac6a'
FIT_SPLITS = ('train', 'valid')
CONDITIONS = ('paired', 'safe', 'contact')
WEIGHTS = (1, 2, 4, 8)


def verify(meta):
    require(meta['splits'] == protocol.SPLITS and meta['reserved'] == protocol.RESERVED
            and tuple(w['seed'] for w in meta['worlds']) == protocol.SEEDS
            and tuple(meta['scenes']) == protocol.SCENES and meta['repeats'] == protocol.REPEATS
            and meta['durations'] == protocol.DURATIONS, 'wrong exposure protocol')


def load(folder, meta, split, active_sha):
    verify(meta)
    require(split in protocol.SPLITS, 'unsupported exposure split')
    series = {}
    for world in meta['worlds']:
        seed = world['seed']
        if seed not in protocol.SPLITS[split]:
            continue
        directory = folder / str(seed)
        sessions = world['sessions']
        require(world['protocol'] == protocol.cohort(seed)
                and world['runtime'] == meta['worlds'][0]['runtime']
                and world['runtime']['jepa/active.bin'] == active_sha
                and world['players'] == world['dropped'] == 0
                and [row['scene'] for row in sessions] == meta['scenes']
                and sum(row['rows'] for row in sessions) == world['rows']
                and {p.stem for p in directory.glob('*.jep')} == set(meta['scenes']),
                f'{seed}: changed runtime or session set')
        for session in sessions:
            scene = session['scene']
            path = directory / f'{scene}.jep'
            observed = protocol.banks.historical.recording(path, seed, scene)
            require(session['onset'] == protocol.onset(seed, scene)
                    and session['ticks'] == protocol.onset(seed, scene) + protocol.duration(seed)
                    and all(session[k] == v for k, v in observed.items() if k != 'sources')
                    and set(session['sources']) == set(observed['sources'])
                    and all(session['sources'][name].items() >= stats.items()
                            for name, stats in observed['sources'].items()), f'{seed}/{scene}: changed recording')
            banks.append_session(series, path, seed, scene)
    return series


def split_condition(series, condition):
    return {k: v for k, v in series.items() if k[1][1].endswith('-' + condition)}


def sequences(series, steps):
    return torch.cat([s.windows(rows, steps) for rows in series.values()])


def features(net, batch):
    predicted = net.encoder(batch[:, 0, :128])
    for action in batch[:, :, 128:144].unbind(1):
        predicted = net.predictor(torch.cat((predicted, action), 1))
    return torch.cat((predicted, torch.ones(len(predicted), 1)), 1)


def fit_risk(x, labels, safe, multiplier):
    """Ridge logistic regression on frozen train latents. Only training controls get extra weight."""
    x = x.double()
    labels = labels.double()
    weights = 1 + (multiplier - 1) * safe.double()
    ridge = torch.eye(x.shape[1], dtype=x.dtype) * 2
    ridge[-1, -1] = 0
    w = torch.zeros(x.shape[1], dtype=x.dtype)
    for _ in range(30):
        p = (x @ w).sigmoid()
        hessian = x.T @ (x * (weights * p * (1 - p))[:, None]) + ridge
        step = torch.linalg.solve(hessian, x.T @ (weights * (p - labels)) + ridge @ w)
        w -= step
        if step.abs().max() < 1e-7:
            break
    require(w.isfinite().all() and w.abs().max() <= 100, 'invalid risk coefficients')
    return w.float()


def validation(net, sets):
    result = {}
    for name, batches in sets.items():
        losses = []
        for batch in batches:
            damage, distance = s.labels(batch[:, -1])
            risk, front = s.rollout(net, batch).T
            losses.append(2 * (risk - damage).square().mean() + (front - distance).abs().mean())
        result[name] = float(torch.stack(losses).mean())
    return result


def fit(previous, train, valid):
    """Use historical validation and both new validation conditions to choose safe weighting."""
    current = train['v083']
    controls = split_condition(current, 'safe')
    other = train['v081'] | train['v082'] | split_condition(current, 'contact')
    # Build windows independently before concatenating. UUID reuse never bridges a recording boundary.
    windows = []
    masks = []
    for parts, safe in ((controls, True), (other, False)):
        for steps in s.HORIZONS:
            batch = sequences(parts, steps)
            windows.append(batch)
            masks.append(torch.full((len(batch),), safe))
    x = torch.cat([features(previous, batch) for batch in windows])
    y = s.labels(torch.cat([batch[:, -1] for batch in windows]))[0]
    mask = torch.cat(masks)
    require(y[mask].sum() == 0 and y.sum() >= banks.MINIMUM, 'invalid training controls')
    held = dict(history=valid['v081'] | valid['v082'],
                safe=split_condition(valid['v083'], 'safe'), contact=split_condition(valid['v083'], 'contact'))
    held = {name: [sequences(parts, steps) for steps in s.HORIZONS] for name, parts in held.items()}
    results = []
    candidate = copy.deepcopy(previous)
    best = float('inf')
    for weight in WEIGHTS:
        candidate.head[0] = fit_risk(x, y, mask, weight)
        metrics = validation(candidate, held)
        score = .2 * metrics['history'] + .3 * metrics['safe'] + .5 * metrics['contact']
        results.append(dict(safe_weight=weight, score=score, **metrics))
        if score < best:
            best, chosen, checkpoint = score, weight, candidate.head.clone()
    candidate.head = checkpoint
    return candidate, chosen, results


def conflicts(batch):
    # Exact input bits seen by a deterministic open-loop rollout. Later observations are hidden.
    keys = torch.cat((batch[:, 0, :128], batch[:, :, 128:144].flatten(1)), dim=1)
    positive = s.labels(batch[:, -1])[0]
    buckets = {}
    for key, event in zip(keys.numpy(), positive.tolist()):
        counts = buckets.setdefault(key.tobytes(), [0, 0])
        counts[int(event)] += 1
    mixed = [(n, p) for n, p in buckets.values() if n and p]
    return dict(mixed_inputs=len(mixed), windows=sum(n + p for n, p in mixed),
                events=sum(p for n, p in mixed), minimum_errors=sum(min(n, p) for n, p in mixed))


def coverage(series, meta, split):
    """Session-based heat counts alongside terminal damage windows at each horizon."""
    result = {}
    for variant in (*protocol.DURATIONS, 'combined'):
        worlds = [w for w in meta['worlds'] if w['seed'] in protocol.SPLITS[split]
                  and variant in ('combined', w['protocol'])]
        seeds = [w['seed'] for w in worlds]
        subset = {key: rows for key, rows in series.items() if key[1][0] in seeds}
        sessions = [row for w in worlds for row in w['sessions']]
        counts = {}
        for name in s.SOURCES.values():
            contact = {key: rows for key, rows in split_condition(subset, 'contact').items() if key[0] == name}
            stats = [row['sources'][name] for row in sessions if row['scene'].endswith('-contact')]
            horizons = {}
            for steps in s.HORIZONS:
                by_recording = []
                for rows in contact.values():
                    batch = s.windows(rows, steps)
                    events = int(s.labels(batch[:, -1])[0].sum())
                    by_recording.append((len(batch), events))
                horizons[steps] = dict(windows=sum(n for n, _ in by_recording),
                                       events=sum(e for _, e in by_recording),
                                       affected_sessions=sum(e > 0 for _, e in by_recording))
            counts[name] = dict(heat=sum(c['heat_injuries'] for c in stats),
                                unlabelled=sum(c['unlabelled_heat'] for c in stats),
                                safe_rows=sum(row['sources'][name]['rows'] for row in sessions
                                              if row['scene'].endswith('-safe')), contact=horizons)
        result[variant] = dict(seeds=seeds, sessions=len(sessions), species=counts)
    return result


def measure(batch, active, candidate, previous, constant):
    outcome = s.compare(batch, active, candidate, constant)
    prior = s.scores(s.rollout(previous, batch), s.labels(batch[:, -1])) if len(batch) else None
    return dict(**outcome, v082=prior, no_damage=len(batch) - outcome['damage_events'])


def summarize(cells):
    # Keep the v082 gates and replace its historical readout by the new frozen baseline.
    result = banks.summarize([dict(cell, v081=cell['v082']) for cell in cells])
    metrics = result['regressions']
    metrics['v082'] = metrics.pop('v081')
    return result


def evaluate(series, train, active, candidate, previous, constant):
    rows = torch.cat(list(series.values()))
    latent = s.evaluate(candidate, train, rows)
    latent['active'] = s.evaluate(active, train, rows)['model']
    latent['v082'] = s.evaluate(previous, train, rows)['model']
    latent['passed'] = s.passes(latent) and latent['model']['mse'] <= latent['active']['mse']
    cells = []
    for layout in (*protocol.banks.LAYOUTS, None):
        selected = {k: rows for k, rows in series.items()
                    if layout is None or k[1][1].split('-')[0] == layout}
        for name in s.SOURCES.values():
            actor = {k: v for k, v in selected.items() if k[0] == name}
            for steps in s.HORIZONS:
                for condition in CONDITIONS:
                    subset = actor if condition == 'paired' else split_condition(actor, condition)
                    batch = sequences(subset, steps)
                    metrics = measure(batch, active, candidate, previous, constant)
                    if layout is None and condition == 'paired':
                        metrics['conflicts'] = conflicts(batch)
                    cells.append(dict(layout=layout, source=condition, species=name, steps=steps,
                                      motion=s.MOTION.get(name, 'ground'), **metrics))
    summary = {
        scope: {condition: summarize([c for c in cells if c['source'] == condition
                                      and (c['layout'] is None) == pooled]) for condition in CONDITIONS}
        for scope, pooled in (('by_layout', False), ('pooled', True))
    }
    aggregate = {}
    for condition in CONDITIONS:
        subset = series if condition == 'paired' else split_condition(series, condition)
        aggregate[condition] = {}
        for steps in s.HORIZONS:
            batch = sequences(subset, steps)
            result = measure(batch, active, candidate, previous, constant)
            if condition == 'paired':
                result['conflicts'] = conflicts(batch)
            aggregate[condition][steps] = result
    paired = summary['by_layout']['paired']
    return dict(latent=latent, cells=cells, summary=summary, aggregate=aggregate,
                passed=latent['passed'] and paired['passed'] == paired['cells'])


def parity(output, report):
    compiler = ROOT / 'tools/jdk/bin/javac'
    java = compiler.with_name('java')
    classes = output / 'java'
    classes.mkdir()
    (output / 'build').mkdir()
    subprocess.run([compiler, '-d', classes, ROOT / 'src/nano/Model.java', ROOT / 'tests/Parity.java',
                    ROOT / 'tests/RolloutParity.java'], cwd=output, check=True)
    checks = []
    for main, fixture in [('nano.Parity', 'candidate.parity'), ('nano.RolloutParity', 'rollout.parity')]:
        command = [java, '-ea', '-cp', classes, main, 'candidate.bin', fixture]
        checks.extend(subprocess.check_output(command, text=True, cwd=output).splitlines())
    java_version = subprocess.check_output([java, '-version'], stderr=subprocess.STDOUT, text=True).splitlines()
    banks.write_report(output / 'parity.json', dict(candidate_sha256=report['candidate_sha256'],
                       fixtures=report['fixtures'], java=java_version[0], tolerance=.0001, results=checks))


@torch.no_grad()
def run(folder, history, streams, output, active_path, previous_path):
    output = output.resolve()
    require(output.is_relative_to(protocol.ROOT.resolve()) and not output.exists(), 'use a fresh exposure083 output')
    torch.set_num_threads(1)
    torch.manual_seed(s.SEED)
    active_sha = protocol.old.sha(active_path)
    require(protocol.old.sha(previous_path) == PREVIOUS, 'incorrect v082 model')
    active, active_version = s.JEPA.read(active_path)
    previous, previous_version = s.JEPA.read(previous_path)
    require(active.head is not None and previous.head is not None, 'need NAN2 checkpoints')
    old, old_sha = banks.read_manifest(history, banks.HISTORY_REFERENCE)
    prior, prior_sha = banks.read_manifest(streams, banks.REFERENCE)
    banks.bank_layouts(prior)
    meta, manifest_sha = banks.read_manifest(folder, REFERENCE)
    verify(meta)
    data = {split: dict(v081=banks.load_history_split(history, old, split, active_sha),
                        v082=banks.load_bank_split(streams, prior, split, active_sha),
                        v083=load(folder, meta, split, active_sha)) for split in FIT_SPLITS}
    train = torch.cat([rows for worlds in data['train'].values() for rows in worlds.values()])
    constant = tuple(float(y.mean()) for y in s.labels(train))
    net, weight, scores = fit(previous, data['train'], data['valid'])
    version = int.from_bytes(hashlib.sha256(net.binary(0)[16:]).digest()[:8], 'big') >> 1
    output.mkdir(parents=True)
    checkpoint = output / 'candidate.bin'
    checkpoint.write_bytes(net.binary(version))
    candidate, frozen = s.JEPA.read(checkpoint)
    require(frozen == version and version not in (active_version, previous_version), 'candidate mismatch')
    report = dict(version=version, previous=active_version, v082_version=previous_version, seed=s.SEED,
                  torch=str(torch.__version__), worlds=protocol.SPLITS, reserved=protocol.RESERVED,
                  historical={split: dict(v081=protocol.base.SPLITS[split], v082=banks.SPLITS[split])
                              for split in FIT_SPLITS}, historical_scenes=banks.HISTORY_SCENES,
                  manifests=dict(v081=old_sha, v082=prior_sha, v083=manifest_sha),
                  active_sha256=active_sha, v082_sha256=PREVIOUS, candidate_sha256=protocol.old.sha(checkpoint),
                  safe_weight=weight, validation=scores, minimum=banks.MINIMUM,
                  constant=dict(damage=constant[0], front_normalized=constant[1]), approved=False)
    report['implementation_sha256'] = {
        path.relative_to(s.ROOT).as_posix(): protocol.old.sha(path)
        for path in [Path(__file__).resolve(), *(Path(module.__file__).resolve()
                     for module in (banks, habitats, s, protocol))]
    }
    banks.write_report(output / 'selection.json', report)
    print('Frozen', version, report['candidate_sha256'], flush=True)

    final = load(folder, meta, 'test', active_sha)
    data['test'] = dict(v083=final)
    report['coverage'] = {split: coverage(worlds['v083'], meta, split) for split, worlds in data.items()}
    report['rows'] = {split: {name: sum(map(len, part.values())) for name, part in worlds.items()}
                      for split, worlds in data.items()}
    report['damage_events'] = {
        split: {name: sum(int(s.labels(rows)[0].sum()) for rows in part.values())
                for name, part in worlds.items()} for split, worlds in data.items()}
    test = torch.cat(list(final.values()))
    fixtures = {'candidate.parity': s.parity(candidate, test),
                'rollout.parity': habitats.rollout_bytes(candidate, final)}
    for name, payload in fixtures.items():
        (output / name).write_bytes(payload)
    report['fixtures'] = {name: hashlib.sha256(payload).hexdigest() for name, payload in fixtures.items()}
    validation = torch.cat([rows for worlds in data['valid'].values() for rows in worlds.values()])
    report['overlap'] = dict(train_valid=s.overlap(train, torch.cat(list(data['valid']['v083'].values()))),
                             train_test=s.overlap(train, test), valid_test=s.overlap(validation, test))
    for split in ('valid', 'test'):
        report[split] = evaluate(data[split]['v083'], train, active, candidate, previous, constant)
        print(split, report[split]['summary']['by_layout'], flush=True)
    report['offline_passed'] = report['valid']['passed'] and report['test']['passed']
    banks.write_report(output / 'report.json', report)
    parity(output, report)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('folder', 'history', 'streams', 'output'):
        parser.add_argument(key, type=Path)
    parser.add_argument('--active', type=Path, required=True)
    parser.add_argument('--v082', type=Path, required=True)
    args = parser.parse_args()
    run(args.folder, args.history, args.streams, args.output, args.active, args.v082)
