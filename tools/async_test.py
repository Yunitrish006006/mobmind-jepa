"""v0.6.1 worker integration in a fresh, loopback-only world on port 25568."""
import json
import re
from needs_test import actor, batch, begin, c, lab, step


HERD = 32
SETTINGS = lab / 'jepa/settings.json'


def pool(workers, limit):
    lines = batch('jepa performance')
    line = next((s for s in lines if '[JEPA]' in s and 'workers=' in s), None)
    assert line, lines
    fields = dict(re.findall(r'(\w+)=([\w.\-]+)', line))
    assert fields['profile'] == 'ECO' and fields['budget'] == '47', line
    assert 'worker_cpu_ms' in fields and 'heap_mb' in fields, line
    counts = {key: int(fields[key]) for key in (
        'workers', 'limit', 'inflight', 'submitted', 'completed', 'applied',
        'stale', 'rejected', 'failures', 'batches')}
    assert counts['workers'] == workers and counts['limit'] == limit, counts
    assert 0 <= counts['inflight'] <= limit and counts['failures'] == 0, counts
    return counts


def herd():
    lines = batch('execute as @e[tag=async_herd] run jepa inspect')
    rows = [dict(re.findall(r'(\w+)=([\w.\-]+)', line))
            for line in lines if '[JEPA] id=' in line]
    result = {r['lineage']: r for r in rows}
    assert len(result) == len(rows) == HERD, rows
    return result


def predictions():
    line = next(line for line in batch('jepa stats') if '[JEPA] stats ' in line)
    assert '/planner' in line, line
    return int(re.search(r'\bpredictions=(\d+)', line).group(1))


def progress(before, limit):
    # Worker completion and a later game-thread commit are separate events.
    # Do not require the pool to finish in a specific sprint or tick.
    for _ in range(8):
        step(60)
        after = pool(2, limit)
        if all(after[k] > before[k] for k in ('submitted', 'completed', 'applied', 'batches')):
            return after
    raise AssertionError((before, after))


def test():
    pool(1, 96)
    batch('gamerule minecraft:spawn_mobs false', 'time set noon',
          'fill -14 189 -14 14 195 14 glass hollow',
          'fill -13 189 -13 13 189 13 stone',
          'execute positioned 0.5 190 0.5 run jepa spawn cow',
          'tag @e[tag=jepa_nano] add probe')
    for _ in range(40):
        step(80)
        if int(actor('probe')['decisions']) > 0:
            break
    else:
        raise AssertionError('arena never ticked')
    print('PASS v0.6 settings retain ECO and budget, enable one worker and limit 96')

    batch('tick freeze', 'jepa clear', 'jepa performance workers 0',
          'jepa performance limit 8')
    sync = pool(0, 8)
    previous = predictions()
    batch(*(f'summon cow {3*(i%8)-10.5} 190 {4*(i//8)-5.5} '
            f'{{Tags:["async_herd","async_{i}"],PersistenceRequired:1b,OnGround:1b}}'
            for i in range(HERD)))
    step(100)
    original = herd()
    assert all(int(row['decisions']) > 0 for row in original.values()), original
    assert predictions() > previous
    assert pool(0, 8)['submitted'] == sync['submitted']
    print('PASS live synchronous mode runs the herd without submitting work')

    # Reacquire the whole herd while frozen so all 32 cows become due together.
    # The ordinary decision budget exceeds the herd, but the worker cap does not.
    batch('jepa performance workers 2', 'jepa mode test', 'jepa mode full')
    before = pool(2, 8)
    limited = progress(before, 8)
    assert limited['rejected'] > before['rejected'], (before, limited)
    assert all(int(row['decisions']) > 0 for row in herd().values())
    print('PASS bounded queue rejects overload while decisions continue', limited)

    batch('jepa performance limit 96')
    resumed = progress(pool(2, 96), 96)
    assert resumed['batches'] < resumed['submitted'], resumed
    print('PASS background batches complete and apply after raising limit', resumed)

    quiet = next(row for row in herd().values() if row['tier'] == 'far' and row['damage'] == '0')
    batch(f'damage {quiet["lineage"]} 1 minecraft:generic')
    step(4)
    hurt = herd()[quiet['lineage']]
    assert hurt['goal'] == 'flee' and hurt['damage'] == '1' and hurt['tier'] == 'near', hurt
    assert int(hurt['decisions']) > int(quiet['decisions']), (quiet, hurt)
    print('PASS damage preempts remote thinking')

    batch('jepa collect start')
    recording = pool(2, 96)
    step(50)
    assert pool(2, 96)['submitted'] == recording['submitted']
    rows = batch('jepa collect stop')
    assert any('collect stop' in line and ' dropped=0 ' in line
               and re.search(r'\brows=[1-9]\d*\b', line) for line in rows), rows
    print('PASS recording produces samples synchronously without new background work')

    progress(pool(2, 96), 96)
    batch('jepa mode test')
    assert actor('async_0') is None
    detached = pool(2, 96)
    step(60)
    after = pool(2, 96)
    assert after['applied'] == detached['applied'] and after['submitted'] == detached['submitted']
    batch('jepa mode full')
    assert herd().keys() == original.keys()
    progress(pool(2, 96), 96)
    print('PASS no commits during release, same individuals resume after reacquisition')

    batch('jepa performance limit 8', 'save-all flush', 'tick unfreeze')
    pool(2, 8)


if __name__ == '__main__':
    assert c.isolated and lab.name.startswith('rebirth-') and not SETTINGS.is_symlink()
    SETTINGS.write_text(json.dumps(dict(mode='FULL', species=['COW', 'WOLF', 'VILLAGER'],
                                        chance=30, profile='ECO', budget=47)))
    begin()
    try:
        test()
    finally:
        c.stop()
    (lab / '3201.log').rename(lab / 'before.log')
    begin()
    try:
        progress(pool(2, 8), 8)
        print('PASS restart retains custom worker count and limit and resumes inference')
    finally:
        c.stop()
