"""Compare CPU, allocation and results of paired searches in an isolated 26.4 world."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import zipfile

from scale_test import Bench, ROOT, SEED, check_floor, prepare, summons

BUILD = ROOT / 'build'
JDK = ROOT / 'tools/jdk/bin'


def install(lab):
    classes = lab / 'probe-classes'
    cp = f'{lab}/mods/nano.jar:{BUILD}/cp/*:{lab}/libraries/net/fabricmc/fabric-loader/0.20.1/*'
    subprocess.run([JDK / 'javac', '--release', '25', '-proc:none', '-cp', cp,
                    '-d', classes, ROOT / 'tests/SearchProbe.java', ROOT / 'tests/FloorProbe.java'], check=True)
    with zipfile.ZipFile(lab / 'mods/search-probe.jar', 'w') as jar:
        jar.writestr('fabric.mod.json', json.dumps(dict(
            schemaVersion=1, id='search_probe', version='1.0.0', environment='server',
            entrypoints={'server': ['nano.SearchProbe']})))
        for path in classes.rglob('*.class'):
            jar.write(path, str(path.relative_to(classes)))


def prepare_probe(bench):
    bench.wait('Done (')
    bench.batch('gamerule minecraft:spawn_mobs false', 'forceload add -80 -80 79 79')
    for _ in range(50):
        bench.sprint(200)
        bench.send('execute if loaded -60 190 -60 if loaded 60 190 60 '
                   'if loaded -60 190 60 if loaded 60 190 -60 run say ready', 'say checked')
        ready = False
        for line in bench.proc.stdout:
            bench.log.write(line)
            if 'ready' in line:
                ready = True
            if 'checked' in line:
                break
        if ready:
            break
    else:
        raise RuntimeError('arena unavailable')
    bench.batch('tick freeze', 'kill @e[type=!player]', 'fill -52 189 -52 52 189 56 stone',
                'setblock 0 190 0 composter')
    for i in range(64):
        x, z = (i % 8)*12-42, (i // 8)*12-42
        if i % 2:
            bench.batch(f'fill {x-1} 190 {z+5} {x+1} 192 {z+5} glass')
        bench.batch(f'summon cow {x+.5} 190 {z+.5} '
                    f'{{UUID:[I;{SEED},9,{i},0],OnGround:1b,Tags:["probe"]}}')


def measure(bench, lab):
    origin = bench.game_time()
    bench.batch('measure_search')
    if origin != bench.game_time():
        raise RuntimeError('unfrozen scene')
    pairs = json.loads((lab / 'search.json').read_text())
    for scene in ('village', 'path'):
        samples = pairs[scene]
        assert len(samples) == 12 and [p['optimizedFirst'] for p in samples] == [False, True]*6
        for p in samples:
            assert (p['positives'] == 64 if scene == 'path' else 0 < p['positives'] < 64)
        for key in ('cpuNs', 'bytes'):
            old, new = (statistics.median(p[variant][key] for p in samples)
                        for variant in ('original', 'optimized'))
            assert old > 0 and new >= 0
            print(scene, key, old, new, round(100*(new/old-1), 2), '%')
    return dict(seed=SEED, actors=64, warmup_pairs=8, pairs=pairs,
                jar_sha256=hashlib.sha256((lab / 'mods/nano.jar').read_bytes()).hexdigest())


def prepare_mixed(bench, feature, suite):
    # Remove the microbenchmark scene. All drives start fresh and this entire
    # sequence stays below the earliest food threshold (1,800 cow ticks).
    bench.batch('jepa rebirth chance 0', 'kill @e[type=!player]', 'fill -50 190 -50 50 192 54 air',
                'fill -51 190 -51 51 193 -51 glass', 'fill -51 190 51 51 193 51 glass',
                'fill -51 190 -50 -51 193 50 glass', 'fill 51 190 -50 51 193 50 glass',
                'jepa memory adaptive', 'jepa performance auto', 'jepa performance workers 1',
                'jepa performance budget 48', 'jepa rebirth chance 0', 'time set noon')
    bench.sprint(25)
    bench.batch('jepa performance search off', 'jepa performance floor off')
    if suite:
        bench.batch('jepa performance spatial off', 'jepa performance support on',
                    'jepa performance contact on', 'jepa performance floor auto',
                    f'jepa performance {feature} off')
    assert bench.stats(0)[feature] == 'off'
    commands = iter(summons())
    for _ in range(50):
        bench.batch(*(next(commands) for _ in range(20)))
    bench.expected = dict(profile='AUTO', workers='1', budget='48')


def mixed(bench, lab, feature, sampled=False, suite=False):
    prepare_mixed(bench, feature, suite)
    start = bench.game_time()
    windows = []
    for mode in ['off', 'on'] + ['off', 'on', 'on', 'off']*(2 if suite else 3):
        active = 'sample' if sampled and mode == 'on' else mode
        command = 'auto' if active == 'sample' else mode
        bench.batch('jepa performance '+feature+' '+command)
        before = bench.stats(1000)
        assert before[feature] == active
        bench.batch('measure_window')
        mspt = bench.sprint(110)
        bench.batch('measure_window')
        after = bench.stats(1000)
        delta = {key: int(after[key])-int(before[key])
                 for key in ('predictions', 'nav_paths', 'path_hits', 'path_misses', 'rejected',
                             'floor_attempts', 'floor_hits', 'floor_checked', 'floor_mismatch')}
        assert delta['predictions'] > 0 and delta['nav_paths'] > 0
        assert after[feature] == active and int(after['floor_mismatch']) == 0
        assert (delta['path_hits'] > 0) == (feature == 'search' and mode == 'on')
        if suite:
            assert before['floor']==after['floor']=='sample'
            for key in ('support_hits','contact_hits','path_column_hits','path_column_misses',
                        'path_column_fallbacks','section_hits','section_misses','spatial_vision','spatial_push',
                        'spatial_collision','spatial_mismatch','spatial_fallback'):
                delta[key] = int(after.get(key,0))-int(before.get(key,0))
            for kind in ('support','contact'):
                assert (delta[kind+'_hits']>0) == (kind!=feature or mode=='on')
            assert (delta['path_column_hits']>0) == (feature=='search' and mode=='on')
            assert not delta['spatial_mismatch'] and not delta['spatial_fallback']
            for kind in ('vision','push','collision'):
                assert (delta['spatial_'+kind]>0) == (feature=='spatial' and mode=='on')
        else:
            assert (delta['floor_hits'] > 0) == (feature == 'floor' and mode == 'on')
        if sampled or suite:
            check_floor(before, after)
        samples = json.loads((lab / 'window.json').read_text())
        assert 110 <= len(samples) <= 112, len(samples)
        costs = {k: [row[k] for row in samples] for k in ('cpuNs', 'bytes', 'wallNs')}
        windows.append(dict(mode=active, mspt=mspt, delta=delta, ticks=costs))
        print(feature, active, mspt, round(statistics.mean(costs['cpuNs'][-110:])/1e6, 3))
    assert bench.game_time() - start < 1800
    return dict(actors=1000, memory='adaptive', model_sha256=hashlib.sha256(
        (lab / 'jepa/active.bin').read_bytes()).hexdigest(), warmup=windows[:2], windows=windows[2:])


def save_report(result, output):
    # A console command can start recording between tick callbacks. Keep the
    # final 110 complete samples, dropping extra ticks around the command.
    sets = result['components'].values() if 'components' in result else [result['mixed']]
    for window in (w for data in sets for w in data['warmup'] + data['windows']):
        for key, values in window['ticks'].items():
            assert 110 <= len(values) <= 112
            window['ticks'][key] = values[-110:]
            assert min(window['ticks'][key]) > 0
    output.write_text(json.dumps(result, indent=2)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--feature', choices=('search', 'floor', 'movement'), default='search')
    parser.add_argument('--sample', action='store_true', help='Compare floor off with auto on a modded server')
    parser.add_argument('--extra', type=Path, action='append', default=[])
    parser.add_argument('--reverse', action='store_true', help='Run movement components in reverse order to check warmup effects')
    parser.add_argument('--resume-verification', action='store_true',
                        help='Recheck all completed movement windows in a fresh world with identical inputs')
    options = parser.parse_args()
    if options.resume_verification and options.feature != 'movement':
        parser.error('--resume-verification requires --feature movement')
    if options.reverse and options.feature != 'movement':
        parser.error('--reverse requires --feature movement')
    feature = options.feature
    if (options.sample and feature != 'floor') or (options.extra and not options.sample and feature!='movement'):
        parser.error('Extra mods require --feature floor --sample or --feature movement')
    output = BUILD / ('floor-sample-probe.json' if options.sample else f'{feature}-probe.json')
    if options.reverse:
        output = output.with_name('movement-reverse.json')
    with tempfile.TemporaryDirectory(prefix='search-probe-', dir=BUILD) as folder:
        lab = Path(folder)
        prepare(lab, BUILD / 'nano.jar')
        install(lab)
        for i, jar in enumerate(options.extra):
            shutil.copyfile(jar, lab / f'mods/extra-{i}.jar')
        args = [JDK / 'java', '-Xms1G', '-Xmx3G', '-XX:ActiveProcessorCount=2']
        if (lab / 'mods/workspace_proxy.jar').exists():
            args.append('-Djavax.net.ssl.trustStore=/etc/ssl/certs/java/cacerts')
        with output.with_suffix('.log').open('w', buffering=1) as log:
            proc = subprocess.Popen([*args, '-jar', 'fabric-server-launch.jar', 'nogui'], cwd=lab,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            bench = Bench(proc, log)
            try:
                prepare_probe(bench)
                extra = {jar.name: hashlib.sha256(jar.read_bytes()).hexdigest() for jar in options.extra}
                parts = ['support','contact','spatial','search']
                if options.reverse:
                    parts.reverse()
                if options.resume_verification:
                    result = json.loads(output.with_suffix('.partial').read_text())
                    assert result['seed'] == SEED and result['feature'] == feature and result['extra'] == extra
                    assert result['jar_sha256'] == hashlib.sha256((lab/'mods/nano.jar').read_bytes()).hexdigest()
                    assert list(result['components']) == parts
                    model = hashlib.sha256((lab/'jepa/active.bin').read_bytes()).hexdigest()
                    for arm in result['components'].values():
                        assert arm['model_sha256'] == model and len(arm['windows']) == 8
                    prepare_mixed(bench, parts[-1], True)
                    result['verification_in_fresh_world'] = True
                else:
                    result = measure(bench, lab)
                    result['feature'] = feature
                    if options.sample or feature=='movement':
                        result['extra'] = extra
                    if feature=='movement':
                        result['components'] = {}
                        for part in parts:
                            result['components'][part] = mixed(bench, lab, part, suite=True)
                            save_report(result, output.with_suffix('.partial'))
                    else:
                        result['mixed'] = mixed(bench, lab, feature, options.sample)
                if feature in ('floor','movement'):
                    if feature == 'movement':
                        bench.batch('jepa performance support on', 'jepa performance contact on')
                    bench.batch('jepa performance floor verify')
                    before = bench.stats(1000)
                    bench.sprint(130)
                    after = bench.stats(1000)
                    checked = int(after['floor_checked']) - int(before['floor_checked'])
                    assert checked == int(after['floor_hits']) - int(before['floor_hits']) > 0
                    assert int(after['floor_mismatch']) == 0
                    result['checked'] = checked
                    if feature=='movement':
                        for kind in ('support','contact'):
                            count = int(after[kind+'_hits'])-int(before[kind+'_hits'])
                            assert count == int(after[kind+'_checked'])-int(before[kind+'_checked']) > 0
                            result[kind+'_checked'] = count
                    bench.batch('kill @e[type=!player]', 'summon cow 0.5 190 0.5 {OnGround:1b,Tags:["floor_probe"]}',
                                'measure_floor')
                    result['geometry'] = int((lab / 'floor-count').read_text())
                    assert result['geometry'] == 5145
            finally:
                if proc.poll() is None:
                    bench.send('stop')
                    for line in proc.stdout:
                        log.write(line)
                if proc.wait():
                    raise RuntimeError(f'Server failed, see {log.name}')
    save_report(result, output)


if __name__ == '__main__':
    main()
