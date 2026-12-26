"""v0.6 scheduler regression on the disposable loopback world, no player required."""
import json
import math
import re
import struct
import time
from needs_test import actor, batch, begin, c, lab, step

HERD = 20
SETTINGS = lab / 'jepa/settings.json'


def performance(profile, budget):
    lines = batch('jepa performance')
    result = next((line for line in lines if f'profile={profile}' in line
                   and re.search(rf'\bbudget={budget}\b', line)), None)
    assert result, lines
    return dict(re.findall(r'(\w+)=([\w.]+)',result))


def herd():
    # Query by tag so unrelated spawns cannot affect the fairness proof.
    lines = batch('execute as @e[tag=tier_herd] run jepa inspect')
    rows = [dict(re.findall(r'(\w+)=([\w.\-]+)', line)) for line in lines if '[JEPA] id=' in line]
    result = {row['lineage']: row for row in rows}
    assert len(rows) == len(result) == HERD, rows
    return result


def check_near(rows):
    for row in rows.values():
        assert row['tier'] == 'near', row
        for field in ('interval', 'rays', 'depth'):
            assert row[field + '_now'] == row[field], row


def recording_herd():
    # The roaming fairness herd can be >10 blocks from home by now. Actor
    # excludes native navigation from JEP2, so start fresh at each cow's home.
    # SEARCH stays eligible for ECO far scheduling, unlike EAT or REST.
    batch('tag @e[tag=tier_herd] add jepa_nano', 'jepa clear',
          'gamerule minecraft:spawn_mobs false')
    cells = [(12*(i%5)-24, 12*(i//5)-18) for i in range(HERD)]
    batch(*(f'fill {x-6} 209 {z-6} {x+6} 214 {z+6} stone hollow' for x,z in cells))
    batch(*(f'summon cow {x+.5} 210 {z+.5} '
            '{Tags:["tier_herd"],PersistenceRequired:1b,OnGround:1b}' for x,z in cells),
          'execute as @e[tag=tier_herd] run jepa needs 95 0')
    step(35)
    rows = herd()
    assert any(row['tier'] == 'far' for row in rows.values()), rows
    check_search(rows)
    return rows


def check_search(rows):
    for row in rows.values():
        assert (row['goal'] == 'search' and row['route'] == 'none' and row['motion'] != 'navigate'
                and row['skill_starts'] == row['damage'] == '0' and row['driver'] == 'jepa'
                and row['food_seen'] == 'false' and row['seen'] == 'none'), row


def test():
    performance('AUTO', 48)
    batch('time set noon', 'fill -14 189 -14 14 195 14 glass hollow',
          'fill -13 189 -13 13 189 13 stone',
          'execute positioned 0.5 190 0.5 run jepa spawn cow', 'tag @e[tag=jepa_nano] add probe')
    # Chunk loading and entity activation complete asynchronously. A fast
    # empty sprint can finish before the force-loaded arena starts ticking.
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        step(80)
        if int(actor('probe')['decisions']) > 0:
            break
        time.sleep(.25)
    else:
        raise AssertionError('arena never ticked')
    assert actor('probe')['tier'] == 'near'
    print('PASS v0.5 settings migration and low-load AUTO')

    batch('jepa clear', 'tick freeze', 'jepa performance eco', 'jepa performance budget 1')
    performance('ECO', 1)
    batch(*(f'summon cow {4*(i%5)-7.5} 190 {4*(i//5)-5.5} '
            f'{{Tags:["tier_herd","tier_{i}"],PersistenceRequired:1b,OnGround:1b}}'
            for i in range(HERD)))
    step(120)
    before = herd()
    assert all(int(row['decisions']) > 0 for row in before.values()), before
    assert any(int(row['deferrals']) > 0 for row in before.values()), before
    step(120)
    after = herd()
    for lineage, row in after.items():
        assert int(row['decisions']) > int(before[lineage]['decisions']), row
    stats = performance('ECO', 1)
    assert stats['peak_normal'] == '1' and int(stats['max_wait']) >= HERD - 1, stats
    # Some cows may be negotiating walls. Select a currently quiet animal.
    quiet = next((r for r in after.values() if r['tier'] == 'far'), None)
    assert quiet and int(quiet['interval_now']) > int(quiet['interval']), quiet
    assert int(quiet['rays_now']) <= int(quiet['rays']), quiet
    print('PASS all 20 cows get repeated decisions under budget 1')

    # Damage a known far-tier member while keeping the low budget active.
    batch(f'damage {quiet["lineage"]} 1 minecraft:generic')
    step(4)
    hurt = herd()[quiet['lineage']]
    assert hurt['damage'] == '1' and hurt['goal'] == 'flee' and hurt['tier'] == 'near', hurt
    assert int(hurt['decisions']) > int(quiet['decisions']), hurt
    print('PASS urgent damage preempts remote scheduling')

    batch('jepa mode test')
    assert actor('tier_0') is None
    batch('jepa mode full')
    performance('ECO', 1)
    assert set(herd()) == set(before)
    saved = json.loads(SETTINGS.read_text())
    assert saved['mode'] == 'FULL' and saved['profile'] == 'ECO' and saved['budget'] == 1, saved
    assert saved['chance'] == 30 and set(saved['species']) == {'COW', 'WOLF', 'VILLAGER'}, saved
    print('PASS performance profile and budget survive mode switch')

    batch('jepa performance full')
    performance('FULL', 1)
    step(65)
    check_near(herd())
    print('PASS full performance profile keeps original species settings')

    batch('jepa performance eco')
    step(80)
    assert any(row['tier'] == 'far' for row in herd().values())
    fresh = recording_herd()
    assert not set(fresh).intersection(before)
    batch('jepa collect start')
    step(50)
    recorded = herd()
    assert set(recorded) == set(fresh)
    check_near(recorded)
    check_search(recorded)
    assert all(int(r['decisions']) > int(fresh[k]['decisions']) for k,r in recorded.items())
    summary = batch('jepa collect stop')
    assert any('collect stop' in line and ' dropped=0 ' in line for line in summary), summary
    files = list((lab/'jepa/data').glob('*.jep'))
    assert len(files) == 1, files
    data = files[0].read_bytes()
    row = struct.Struct('>Bq272f')
    assert data[:4] == b'JEP2' and (len(data)-4) % row.size == 0
    cow_rows = 0
    for source, seed, *sample in row.iter_unpack(data[4:]):
        assert seed == 3201 and all(map(math.isfinite, sample))
        assert source == 2, source
        cow_rows += 1
    assert any(f'collect stop actors={HERD} rows={cow_rows} dropped=0 ' in line for line in summary), summary
    # Expect 9-10 pairs per cow. Allow one window for warmup / sprint boundaries.
    assert HERD * 8 <= cow_rows <= HERD * 11, cow_rows
    print('PASS collection pins full fidelity and records five-tick JEP2 pairs', cow_rows)
    batch('jepa performance budget 17', 'tick unfreeze')
    performance('ECO', 17)


if __name__ == '__main__':
    assert c.isolated and lab.name.startswith('rebirth-') and not SETTINGS.is_symlink()
    # Exercise the old three-field configuration even when using a new release.
    SETTINGS.write_text(json.dumps(dict(mode='FULL', species=['COW','WOLF','VILLAGER'], chance=30)))
    begin()
    try:
        test()
    finally:
        c.stop()
    (lab / '3201.log').rename(lab / 'before.log')
    begin()
    try:
        performance('ECO', 17)
        batch('jepa performance budget 48', 'jepa performance auto')
        performance('AUTO', 48)
        print('PASS custom performance settings survive server restart')
    finally:
        c.stop()
