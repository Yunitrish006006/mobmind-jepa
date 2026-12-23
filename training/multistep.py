"""Train the existing NAN2 predictor and readouts on open-loop JEPA rollouts."""
import copy

import torch
from torch.nn import functional as F

from training import species


def _sequences(series):
    # Every eligible start contributes, even near the end of a recording where
    # only shorter horizons are available. Never concatenate before windowing.
    if not series:
        raise ValueError('empty split')
    batches = {}
    for steps in species.HORIZONS:
        sequences = torch.cat([species.windows(rows, steps) for rows in series.values()])
        if not len(sequences):
            raise ValueError(f'no continuous {steps}-step windows')
        batches[steps] = sequences
    return batches


def _loss(net, teacher, sequences):
    z = net.encoder(sequences[:, 0, :128])
    pred = z
    for action in sequences[:, :, 128:144].unbind(1):
        pred = net.predictor(torch.cat((pred, action), 1))

    last = sequences[:, -1]
    with torch.no_grad():
        target = teacher(last[:, 144:])
    dynamics = (pred - target).square().mean()
    # Retain the one-step model's anti-collapse penalties on the starting latent.
    centered = z - z.mean(0)
    cov = centered.T @ centered / max(1, len(z) - 1)
    var = cov.diagonal()
    variance = torch.relu(1 - (var + 1e-4).sqrt()).mean()
    covariance = (cov.square().sum() - var.square().sum()) / 32

    damage, distance = species.labels(last)
    # Train on raw logits and unclamped distance so saturated predictions still
    # get gradients. Validation uses the same sigmoid/clamp as the Java runtime.
    risk, front = F.linear(pred, net.head[:, :32], net.head[:, 32]).T
    risk_loss = F.binary_cross_entropy_with_logits(risk, damage)
    distance_loss = F.smooth_l1_loss(front, distance, beta=.02)
    return dynamics + variance + .04 * covariance + risk_loss + distance_loss


@torch.no_grad()
def _score(net, train, validation, active_mse):
    """Prefer passing latent checks, then minimize mean (2 Brier + normalized MAE).

    Each horizon has equal weight. Final acceptance still requires every
    individual species/terrain/horizon cell to pass its own checks.
    """
    stats = species.evaluate(net, train, validation[1][:, 0])
    passed = species.passes(stats) and stats['model']['mse'] <= active_mse
    errors = []
    for sequences in validation.values():
        risk, front = species.rollout(net, sequences).T
        damage, distance = species.labels(sequences[:, -1])
        errors.append(2 * (risk - damage).square().mean() + (front - distance).abs().mean())
    return not passed, float(torch.stack(errors).mean())


def fit(active, training, validation, epochs=species.EPOCHS):
    """Return a NAN2 checkpoint, its selected epoch and the train-only constant."""
    if not 1 <= epochs <= species.EPOCHS:
        raise ValueError(f'epochs must be in 1..{species.EPOCHS}')
    torch.set_num_threads(1)
    generator = torch.Generator().manual_seed(species.SEED)
    batches = _sequences(training)
    held = _sequences(validation)
    train = batches[1][:, 0]
    active_mse = species.evaluate(active, train, held[1][:, 0])['model']['mse']
    net = copy.deepcopy(active)
    base = species.fit_head(net, train)
    # NAN2 serializes the 2x33 readout separately from the network parameters.
    net.head.requires_grad_(True)
    teacher = copy.deepcopy(net.encoder).requires_grad_(False)
    optimizer = torch.optim.AdamW([*net.parameters(), net.head], lr=.001)
    best = None
    for epoch in range(1, epochs + 1):
        chunks = [(steps, indices) for steps, sequences in batches.items()
                  for indices in torch.randperm(len(sequences), generator=generator).split(256)]
        for i in torch.randperm(len(chunks), generator=generator).tolist():
            steps, indices = chunks[i]
            loss = _loss(net, teacher, batches[steps][indices])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            with torch.no_grad():
                for t, p in zip(teacher.parameters(), net.encoder.parameters()):
                    t.lerp_(p, .01)
        score = _score(net, train, held, active_mse)
        if best is None or score < best:
            best, checkpoint, chosen = score, copy.deepcopy(net), epoch
        elif epoch - chosen >= 7:
            break
    checkpoint.head = checkpoint.head.detach()
    weights = torch.cat([p.detach().flatten() for p in (*checkpoint.parameters(), checkpoint.head)])
    if not weights.isfinite().all() or weights.abs().max() > 100:
        raise ValueError('invalid NAN2 checkpoint')
    return checkpoint, chosen, base
