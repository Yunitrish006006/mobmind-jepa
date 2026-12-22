"""Paired cow trials in disposable worlds. Run --baseline before comparison.

Seeds fix worlds and cow personalities. Minecraft movement RNG and worker
timing are not replayed. Times and zone entries are sampled in game ticks.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import uuid

ROOT = Path(__file__).resolve().parents[1]
COW = '@e[tag=subject,limit=1]'
ZONE = '@e[tag=subject,x=0.5,y=190,z=0.5,distance=..1.25,limit=1]'
SCENARIOS = ('food', 'moved', 'hazard', 'wolf')
MODES = ('off', 'places', 'adaptive')
INTERVAL = 5
LIMIT = 300


def step(ticks):
    c.send(f'tick sprint {ticks}')
    for line in c.proc.stdout:
        c.log.write(line)
        if 'Sprint completed' in line:
            return
    raise RuntimeError('server exited during sprint')


def arena(seed, port):
    c.launch(seed, port)
    batch('gamerule minecraft:spawn_mobs false', 'forceload add -32 -32 31 31', 'jepa mode full', 'jepa rebirth chance 0',
          'jepa performance auto', 'jepa performance budget 48', 'time set noon')
    step(620)
    batch('tick freeze', 'kill @e[type=!player]', 'fill -18 189 -18 18 189 18 stone',
          'fill -18 190 -18 18 194 18 glass hollow',
          'fill -17 190 -17 17 193 17 air')
    # Wait for actual AI ticks, not just loaded chunks.
    for _ in range(40):
        batch('execute unless entity @e[tag=probe] run summon cow 0.5 190 0.5 '
              '{Tags:["probe"],PersistenceRequired:1b}')
        step(100)
        probe = actor('probe')
        if probe and int(probe['decisions']):
            batch('kill @e[tag=probe]')
            return
    raise RuntimeError('arena not ticking')


def needs(hunger, fatigue=0):
    return f'execute as {COW} run jepa needs {hunger} {fatigue}'


def setup(seed, mode, scenario):
    identity = uuid.uuid5(uuid.NAMESPACE_URL, f'mobmind/{seed}/{scenario}')
    parts = ','.join(map(str, struct.unpack('>iiii', identity.bytes)))
    batch('kill @e[tag=subject]', 'kill @e[tag=hunter]')
    step(25)  # release UUID and finish death animation
    batch('kill @e[type=item]', 'fill -5 189 -5 5 189 8 stone', f'jepa memory {mode}',
          'summon cow 0.5 190 0.5 {Tags:["subject"],PersistenceRequired:1b,'
          f'OnGround:1b,Rotation:[0f,0f],UUID:[I;{parts}]}}',
          needs(0 if scenario in ('hazard', 'wolf') else 100))
    state = actor('subject')
    if (not state or state['lineage'] != str(identity) or state['memory_mode'].lower() != mode
            or int(state['places']) or int(state['decisions'])):
        raise RuntimeError(f'invalid initial state {state}')
    return state


def reposition(z, yaw, x=0.5, body=None):
    batch(f'tp {COW} {x} 190 {z} {yaw} 0',
          f'data merge entity {COW} {{Motion:[0d,0d,0d],OnGround:1b}}', body or needs(100))


def fed(before, after):
    return (int(after['eat_ticks']) > int(before['eat_ticks'])
            and float(after['hunger']) < float(before['hunger']))


def trial(seed, mode, scenario):
    initial = setup(seed, mode, scenario)
    row = dict(seed=seed, mode=mode, scenario=scenario, uuid=initial['lineage'],
               zone_entries=0, actions=[], elapsed=0, arrived=False, repeat_hurt=False)
    if scenario == 'moved':
        row['return_trip'] = dict(outcome='ineligible')
    if scenario == 'wolf':
        batch('summon wolf 0.5 190 3.5 {Tags:["hunter"],NoAI:1b,PersistenceRequired:1b}')
        if not any('wolf_ready' in line for line in batch(
                'execute if entity @e[tag=hunter] run say wolf_ready')):
            raise RuntimeError('missing stationary wolf')
    elif scenario == 'hazard':
        batch(f'damage {COW} 1 minecraft:generic')
        step(2420)  # expire 600-tick pain and the original 2400-tick Mind echo
        if not (state := actor('subject')):
            return dict(row, outcome='setup_death')
        if int(state['damage']) != 1:
            raise RuntimeError(f'expected one initial injury {state}')
        batch('fill -3 189 1 3 189 4 grass_block')
        reposition(-1.1, 0)
    else:
        batch('fill -1 189 -1 1 189 1 grass_block')
        step(45)
        if not (state := actor('subject')):
            return dict(row, outcome='setup_death')
        if not fed(initial, state):
            return dict(row, outcome='setup_no_meal')
        row['training_eat_ticks'] = int(state['eat_ticks'])
        batch(needs(0, 100))
        step(50)  # expire food cache while resting
        if scenario == 'moved':
            batch('fill -1 189 -1 1 189 1 stone', 'fill -2 189 5 2 189 7 grass_block')
        reposition(-7.5, 180)

    result = measure(scenario, row)
    # Only an actual second meal gives a cow a new location to remember.
    # Approach from the side on the next visit, after cache and cooldown expire.
    if scenario == 'moved' and result['outcome'] == 'meal':
        batch(needs(0, 100))
        step(100)
        reposition(0.5, 90, x=-7.5)
        result['return_trip'] = measure(scenario, dict(zone_entries=0, actions=[], elapsed=0,
                                                      arrived=False, repeat_hurt=False))
    return result


def measure(scenario, row):
    start = actor('subject')
    if not start:
        return dict(row, outcome='setup_death')
    row['start_hunger'] = int(float(start['hunger']))
    row['start_fatigue'] = int(float(start['fatigue']))
    if float(start['hunger']) != (0 if scenario == 'wolf' else 100) or float(start['fatigue']) != 0:
        raise RuntimeError(f'needs reset failed {start}')
    row['start_places'] = int(start['places'])
    # Count physical contact with the food area separately from eating.
    bounds = {'food': '-1 189 -1 2 2 2', 'moved': '-2 189 5 4 2 2', 'hazard': '-3 189 1 6 2 3'}
    probes = []
    if scenario in bounds:
        box = ','.join(f'{k}={v}' for k, v in zip(('x','y','z','dx','dy','dz'), bounds[scenario].split()))
        probes.append(f'execute if entity @e[tag=subject,{box}] run say on_patch')
    if scenario in ('hazard', 'moved'):
        probes.append(f'execute if entity {ZONE} run say inside_zone')
    inside = False
    last = None
    outcome = 'timeout'
    # A new threat forces another scan next tick, often already facing away.
    # The first managed tick initializes Actor. A frozen 26.4 sprint
    # advances one extra tick. Check game time instead of assuming it.
    interval = 2 if scenario == 'wolf' else INTERVAL
    def game_time(lines):
        return next(int(m[1]) for line in lines if (m := re.search(r'The game time is (\d+)', line)))
    origin = game_time(batch('time query gametime'))
    row['sample_interval'] = interval
    for t in range(interval, LIMIT + 1, interval):
        step(interval - 1)
        row['elapsed'] = t
        lines = batch(*probes, f'execute as {COW} run jepa inspect', 'time query gametime')
        if game_time(lines)-origin != t:
            raise RuntimeError(f'Unexpected game time at sample {t}')
        if any('on_patch' in s for s in lines):
            row['arrived'] = True
        state = next((dict(re.findall(r'(\w+)=([\w.\-]+)', s))
                      for s in lines if '[JEPA] id=' in s), None)
        if scenario in ('hazard', 'moved'):
            here = any('inside_zone' in line for line in lines)
            if here and not inside:
                row['zone_entries'] += 1
                if scenario == 'hazard' and row['zone_entries'] == 1:
                    batch(f'damage {ZONE} 1 minecraft:generic')
                    state = actor('subject')
                    row['repeat_hurt'] = not state or int(state['damage']) > int(start['damage'])
            inside = here
        if not state or float(state['hp']) <= 0:
            outcome = 'death'
            break
        row.update(hp=float(state['hp']), hunger=float(state['hunger']),
                   eat_ticks=int(state['eat_ticks']) - int(start['eat_ticks']),
                   damage=int(state['damage']) - int(start['damage']),
                   misses=int(state['misses']) - int(start['misses']),
                   places=int(state['places']), learned_meals=int(state['learned_meals']),
                   learned_hurts=int(state['learned_hurts']))
        if scenario == 'hazard' and row['damage'] > 0:
            row['repeat_hurt'] = True
        if state['decisions'] == start['decisions']:
            continue
        action = {k: state[k] for k in ('goal', 'motion', 'recall', 'seen', 'food_seen')}
        if action != last:
            row['actions'].append(dict(tick=t, **action))
            last = action
        if scenario == 'wolf':
            if int(state['decisions']) != int(start['decisions']) + 1:
                raise RuntimeError('missed first wolf decision')
            row['focused'] = state.get('focused') == 'true'
            outcome = 'seen' if state['seen'] == 'wolf' else 'blind_spot'
            break
        if fed(start, state):
            outcome = 'meal'
            break
    if scenario == 'hazard' and outcome != 'death':
        # Remove the scripted danger, give all modes an identical safe crossing.
        before_probe = int(state['safe_visits'])
        batch(needs(0, 100))
        step(2450)
        # Let the cow settle before teleporting. An inherited walk or jump
        # can otherwise move it out of range before its first grounded check.
        batch(needs(0, 100))
        step(25)
        reposition(0.5, 0, body=needs(0, 100))
        step(25)
        entered = actor('subject')
        if not any('at_center' in s for s in batch(
                'execute if entity @e[tag=subject,x=0.5,y=190,z=0.5,distance=..1] run say at_center')):
            raise RuntimeError('probe did not settle inside the old danger zone')
        reposition(-4.5, 0, body=needs(0, 100))
        step(60)
        exited = actor('subject')
        if not any('outside' in s for s in batch(
                'execute if entity @e[tag=subject,x=0.5,y=190,z=0.5,distance=1.51..] run say outside')):
            raise RuntimeError('probe did not leave the old danger zone')
        row['cleared_probe'] = dict(before=int(entered['places']), after=int(exited['places']),
                                    safe_visits=int(exited['safe_visits']) - int(entered['safe_visits']),
                                    during_wait=int(entered['safe_visits']) - before_probe)
    return dict(row, outcome=outcome)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', action='store_true', help='off only')
    parser.add_argument('--seeds', nargs='+', type=int, default=[7101, 7102, 7103])
    parser.add_argument('--scenarios', nargs='+', choices=SCENARIOS, default=SCENARIOS)
    parser.add_argument('--port',type=int,default=25572)
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds) or 0 in args.seeds:
        parser.error('choose distinct nonzero seeds')
    (ROOT / 'build').mkdir(exist_ok=True)
    global actor, batch, c
    from rebirth_test import actor, batch, c
    modes = MODES[:1] if args.baseline else MODES
    name = 'baseline' if args.baseline else 'comparison'
    path = c.lab / f'memory-{name}.json'
    report = dict(seeds=args.seeds, modes=modes, profile='AUTO', budget=48,
                  interval=INTERVAL, limit=LIMIT, hunger=100, wolf_hunger=0, fatigue=0,
                  model_sha256=hashlib.sha256((c.lab / 'jepa/active.bin').read_bytes()).hexdigest(),
                  jar_sha256=hashlib.sha256((c.lab / 'mods/nano.jar').read_bytes()).hexdigest(),
                  trials=[])
    for seed in args.seeds:
        try:
            arena(seed, args.port)
            for scenario in args.scenarios:
                for mode in modes:
                    row = trial(seed, mode, scenario)
                    report['trials'].append(row)
                    path.write_text(json.dumps(report, indent=2) + '\n')
                    print(seed, scenario, mode, row['outcome'], row['elapsed'],
                          'entries', row['zone_entries'], 'hurt', row['repeat_hurt'], flush=True)
        finally:
            if c.proc.poll() is None:
                c.stop()
    print(path)


if __name__ == '__main__':
    main()
