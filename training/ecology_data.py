"""Validate a single three-species ecology recording.

JEP2 stores a source code but no individual ID or clock. The collector must
independently verify one fixed actor per species and the sampling cadence.
Never join recordings, even when their seeds and endpoint observations match.
"""
from pathlib import Path

import numpy as np


SOURCES = {7: 'sheep', 8: 'pig', 10: 'rabbit'}
ROW = np.dtype([('source', 'u1'), ('seed', '>i8'), ('values', '>f4', (272,))])


def _validate(path, values):
    if not np.isfinite(values).all() or (np.abs(values) > 100).any():
        raise ValueError(f'{path}: invalid value')
    if (np.abs(values[:, 128:144]) > 1).any():
        raise ValueError(f'{path}: invalid action')
    for obs in (values[:, :128], values[:, 144:]):
        rays = obs[:, :120].reshape(-1, 8)
        kinds = rays[:, 1:]
        if ((rays[:, 0] < 0).any() or (rays[:, 0] > 1.001).any()
                or not ((kinds == 0) | (kinds == 1)).all()
                or not (kinds.sum(axis=1) == 1).all()):
            raise ValueError(f'{path}: invalid ray')
        flags = obs[:, [124, 125, 127]]
        if ((obs[:, 123] < 0).any() or (obs[:, 123] > 1).any()
                or (np.abs(obs[:, 126]) > 1).any()
                or not ((flags == 0) | (flags == 1)).all()):
            raise ValueError(f'{path}: invalid actor state')


def _moving(name, obs):
    # Count observed motion, not a requested move or jump. Grounded mobs
    # normally have a nonzero vertical velocity even when standing still.
    horizontal = np.abs(obs[:, 120]) + np.abs(obs[:, 122])
    if name == 'rabbit':
        return ((obs[:, 124] == 0) & (obs[:, 125] == 0)
                & ((horizontal > .01) | (np.abs(obs[:, 121]) > .01)))
    return (obs[:, 124] == 1) & (horizontal > .01)


def _read(path, expected_seed):
    raw = Path(path).read_bytes()
    if raw[:4] != b'JEP2':
        raise ValueError(f'{path}: expected JEP2 header')
    if (len(raw) - 4) % ROW.itemsize:
        raise ValueError(f'{path}: truncated row')
    rows = np.frombuffer(raw, dtype=ROW, offset=4)
    codes = set(map(int, np.unique(rows['source'])))
    if 1 in codes:
        raise ValueError(f'{path}: player in ecology recording')
    if codes != set(SOURCES):
        raise ValueError(f'{path}: expected sources {sorted(SOURCES)}, found {sorted(codes)}')
    seed = int(rows['seed'][0])
    if (expected_seed is not None and seed != expected_seed) or (rows['seed'] != seed).any():
        raise ValueError(f'{path}: mixed or unexpected seed')
    counts, series = {}, {}
    for code, name in SOURCES.items():
        values = rows['values'][rows['source'] == code].astype(np.float32)
        _validate(path, values)
        start, end = values[:, :128], values[:, 144:]
        motion = _moving(name, start) | _moving(name, end)
        if not motion.any():
            raise ValueError(f'{path}: no observed movement for {name}')
        damage = (end[:, 123] < start[:, 123] - 1e-5) | (end[:, 127] > start[:, 127])
        # Require bitwise endpoint equality, as in training.species.windows.
        matches = end[:-1].view(np.uint32) == start[1:].view(np.uint32)
        breaks = np.flatnonzero(~matches.all(axis=1)) + 1
        runs = tuple(np.split(values, breaks))
        series[name] = runs
        counts[name] = dict(rows=len(values), damage_events=int(damage.sum()),
                            motion_rows=int(motion.sum()), gaps=len(breaks),
                            runs=len(runs), longest_run=max(map(len, runs)))
    return dict(seed=seed, rows=len(rows), players=0, sources=counts), series


def summarize(path, expected_seed=None):
    """JSON-ready counts. A motion row has observed movement at either endpoint."""
    return _read(path, expected_seed)[0]


def load(path, expected_seed=None):
    """Map species names to tuples of continuous native float32 [n, 272] arrays."""
    return _read(path, expected_seed)[1]
