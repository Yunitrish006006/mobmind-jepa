"""Check regional lifecycle counters on a frozen stage server."""
if __package__:
    from .ecology_population import fields, require
else:
    from ecology_population import fields, require


ADDS = ('birth', 'natural', 'spawn', 'conversion_in', 'split', 'dimension_in',
        'migration_in', 'reload', 'hive_out', 'bucket_out')
LOSSES = ('death', 'conversion_out', 'dimension_out', 'migration_out', 'disappear',
          'removed', 'unload', 'hive_in', 'bucket_in')
COUNTERS = ('live', *ADDS, *LOSSES, 'reborn')


def regions(bench, kinds, cells, dimension='minecraft:overworld'):
    # Pens can straddle the x/z origin. Verify each 64x64 cell before summing
    # adjacent cells, so opposite errors cannot cancel out in the report.
    requests = [(kind, x, z) for kind in kinds for x, z in cells]
    lines = bench.query(*(f'execute in {dimension} positioned {x*64} 96 {z*64} run jepa ecology region {kind}'
                          for kind, x, z in requests))
    rows = [fields(line) for line in lines if line.startswith('region=')]
    totals = {kind: dict.fromkeys(COUNTERS, 0) for kind in kinds}
    for (kind, x, z), row in zip(requests, rows, strict=True):
        require((row['region'], row['dimension'], int(row['rx']), int(row['rz'])) == (kind, dimension, x, z)
                and row['overflow'] == row['residual'] == '0', row)
        counts = {key: int(row[key]) for key in COUNTERS}
        require(min(counts.values()) >= 0 and counts['live'] == sum(counts[k] for k in ADDS)
                - sum(counts[k] for k in LOSSES), row)
        for key, value in counts.items():
            totals[kind][key] += value
    return totals


def delta(before, after, *, adjacent=False, **expected):
    """Require exactly these changes, allowing balanced moves inside joined pens."""
    actual = {k: after[k] - before.get(k, 0) for k in COUNTERS}
    if adjacent:
        require(actual['migration_in'] == actual['migration_out'] >= 0, (before, after))
        actual.pop('migration_in')
        actual.pop('migration_out')
    require({k: v for k, v in actual.items() if v} == expected, (before, after, expected))
