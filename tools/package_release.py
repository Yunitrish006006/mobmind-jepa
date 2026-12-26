from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import hashlib,io,zipfile,json,struct,zlib

root=Path(__file__).resolve().parents[1]
dest=root/'build/release'
project_files = ['README.md','RESULTS.md','docs/survival.pdf','docs/skills.pdf','docs/performance.pdf','docs/inference.pdf','docs/memory-v07.md','docs/species-dataset.md','docs/species-training.md','docs/habitats.md','docs/food-search.md','docs/wolf-trial.md','setup.sh','build.sh','test.sh','start.sh','server/mods/nano.jar',
                 'server/jepa/active.bin','server/jepa/settings.json','server/jepa/approved.bin','server/jepa/previous.bin',
                 'tools/movement_test.py','tools/movement_report.py','tools/compare_species.py','tools/skill_trial.py','tools/behavior_profile.py','tools/floor_compat.py','tools/behavior_benchmark.py','tools/terrain.py','tools/capture.py','tools/species_test.py','tools/rebirth_test.py','tools/chance_test.py','tools/needs_test.py','tools/skills_test.py','tools/tier_test.py','tools/async_test.py','tools/scale_test.py','tools/scale_compare.py','tools/spatial_benchmark.py','tools/navigation_test.py','tools/navigation_diagnosis.py','tools/completion_test.py','tools/survival_trials.py','tools/task_report.py','tools/SpatialProfile.java','tools/package_release.py',
                 'tools/perception_test.py','tools/places_test.py','tools/memory_benchmark.py','tools/memory_report.py','tools/memory_load.py','tools/search_probe.py','tools/capture_species.py','tools/species_dataset.py','tools/habitats.py','tools/habitat_export.py','tools/food_report.py']
research_tools = ['tools/banks.py', 'docs/banks.md', 'docs/bank-training.md']
research_reports = [
    'docs/benchmarks/v082/manifest.json',
    'docs/benchmarks/v082/training.json',
    'docs/benchmarks/v082/parity.json',
]


# Shared by the 0.8.2 and 0.8.4 research projects.
NPC_SHA256 = {
    '1797759790000': '87e29c96be495539bcc4ecaa5f6c148d56800870337166cb9db554d5f6afc0be',
    '1797759819147': 'c28b933d088e6802d3db3d9661831691b2fc1c162c764c3fd520eaee832a261b',
    '1797759856089': '7f340a7d3f50594ee7de28ff70c8d0e7c7d8f24f9ef67e028d8e90fe625aa60b',
    '1797759947174': 'e40d9a4d10c707412c31f1ca00477b7356cce85003e954557583772579d3a782',
    '1797759899935': 'a1264aa6e5c0d47e9912105b06cb6fff7bf68b8f6ab1462f48a8fca8390e7a08',
    '1797760006343': '3f472594967d51f0f575f293a7e9215124c46e31688f3814f98a181db464a5fc',
}



def npc_recordings():
    names = set()
    for stem, expected in NPC_SHA256.items():
        name = f'server/jepa/data/{stem}.jep'
        data = (root / name).read_bytes()
        if (hashlib.sha256(data).hexdigest() != expected or data[:4] != b'JEP1'
                or len(data) <= 4 or (len(data)-4) % 1097 or any(data[4::1097])):
            raise ValueError(f'{name} does not match the original NPC-only JEP1 data')
        names.add(name)
    return names


def package_research():
    metadata = json.loads((root / 'src/fabric.mod.json').read_bytes())
    if metadata.get('version') != '0.8.1':
        raise ValueError('use the original 0.8.2 research checkout with 0.8.1 sources')
    runtime = json.loads((root / 'docs/benchmarks/v081/runtime.json').read_text())
    published_runtime = {
        'server/mods/nano.jar': runtime['jar_sha256'],
        'server/jepa/active.bin': runtime['model_sha256'],
        'server/jepa/approved.bin': runtime['model_sha256'],
        'server/jepa/previous.bin': '4106a68b8d18c4b20789ba3c1db1956adfed4024d1366c0a4c196ffba7af7d81',
    }
    for name, expected in published_runtime.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'{name} does not match the 0.8.1 baseline')

    manifest, training, parity = (json.loads((root / name).read_bytes())
                                  for name in research_reports)
    if (training['manifest_sha256'] != hashlib.sha256((root / research_reports[0]).read_bytes()).hexdigest()
            or training['active_sha256'] != runtime['model_sha256']
            or training['candidate_sha256'] != parity['candidate_sha256']
            or training['fixtures'] != parity['fixtures']
            or training['approved'] is not False):
        raise ValueError('inconsistent 0.8.2 benchmark reports')
    for source, expected in manifest['collector'].items():
        if hashlib.sha256((root / 'tools' / source).read_bytes()).hexdigest() != expected:
            raise ValueError(f'{source} differs from the audited collector')

    members = set(project_files + research_tools + research_reports +
                  ['.github/README.md', '.github/inference.png', '.github/tps.png',
                   'training/banks.py', 'tests/test_banks.py', 'tests/test_training_banks.py'])
    members.update(npc_recordings())

    source_dirs = {
        'src': {'.java', '.json'},
        'training': {'.py'},
        'tools/cloud': {'.java', '.json', '.sh'},
        'tests': {'.java', '.py'},
    }
    for directory, suffixes in source_dirs.items():
        for path in (root / directory).rglob('*'):
            if path.is_file() and path.suffix in suffixes:
                members.add(path.relative_to(root).as_posix())
    benchmarks = root / 'docs/benchmarks'
    historical_versions = (
        'v061', 'v070', 'v071', 'v072', 'v073', 'v074', 'v075', 'v076', 'v077', 'v078',
        'v079', 'v0710', 'v0711', 'v0715', 'v0791', 'v0792', 'v080', 'v081',
    )
    for directory in (benchmarks, *(benchmarks / version for version in historical_versions)):
        members.update(path.relative_to(root).as_posix() for path in directory.glob('*.json'))
    for stem in ('1797759886655', '1797760072885', '1797769274401'):
        for suffix in ('bin', 'json', 'parity'):
            members.add(f'server/jepa/reports/{stem}.{suffix}')
    members.add('server/jepa/reports/last.json')

    dest.mkdir(parents=True, exist_ok=True)
    staging = dest.parent / 'delivery082'
    staging.mkdir(exist_ok=True)
    path = dest / 'MC-JEPA-Nano-v0.8.2-Research-Project.zip'
    with TemporaryDirectory(dir=staging) as directory:
        temp_path = Path(directory) / path.name
        with zipfile.ZipFile(temp_path, 'w') as archive:
            for name in sorted(members):
                source = root / name
                if not source.is_file() or source.resolve() != source:
                    raise ValueError(f'expected a regular project file: {name}')
                # Keep archive bytes independent of checkout mtimes and umask.
                info = zipfile.ZipInfo(f'nano/{name}')
                info.create_system = 3
                mode = 0o755 if source.suffix == '.sh' else 0o644
                info.external_attr = (0o100000 | mode) << 16
                archive.writestr(info, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(temp_path) as archive:
            if archive.testzip() is not None:
                raise ValueError('invalid research archive')
        temp_path.replace(path)
    print(path, len(members), path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())


reports = root / 'docs/benchmarks'
V090_REPORTS = ('herd', 'window', 'life', 'benchmark-off090', 'benchmark-familiar090', 'benchmark-alarm090', 'cost')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(version, name):
    return json.loads((reports / version / f'{name}.json').read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_social(jar_sha, model_sha):
    import herd_report
    import herd_window
    import social_cost
    import social_life

    for name, tool in [('herd', herd_report), ('window', herd_window), ('life', social_life)]:
        tool.verify(read('v090', name), jar_sha, model_sha)
    runs = [read('v090', f'benchmark-{mode}090') for mode in social_cost.MODES]
    cost = read('v090', 'cost')
    require(cost == social_cost.compare(*runs) and cost['jar_sha256'] == jar_sha
            and cost['model_sha256'] == model_sha, 'social benchmark mismatch')


def package_delivery(version):
    import os
    import sys
    sys.dont_write_bytecode = True
    from hunt_report import report as hunt_report
    from scale_compare import compare

    tag = 'v' + version.replace('.', '')
    staging = root / 'build' / ('delivery' + tag[1:])
    jar = staging / 'nano.jar'
    active = root / 'server/jepa/active.bin'
    # Bind the frozen runtime to the exact audited checkout, including added files.
    sources = sorted((path for path in (root / 'src').rglob('*') if path.is_file()), key=str)
    require(all(p.resolve() == p and p.suffix in ('.json', '.java') for p in sources), 'invalid source')
    hashes = ''.join(f'{digest(p)}  {p.relative_to(root).as_posix()}\n' for p in sources)
    require(hashes == (staging / 'src.sha256').read_text(), f'{version} source manifest mismatch')
    classes = {'nano/HuntSearch.class', 'nano/Skills.class'}
    if tag == 'v090':
        classes.update(('nano/Social.class', 'nano/Herd.class'))
    with zipfile.ZipFile(jar) as runtime:
        metadata = json.loads(runtime.read('fabric.mod.json'))
        require(metadata['id'] == 'mc_jepa_nano' and metadata['version'] == version
                and runtime.testzip() is None and classes.issubset(runtime.namelist()), f'invalid {version} runtime')
        for name in ('fabric.mod.json', 'nano.mixins.json'):
            require(runtime.read(name) == (root / 'src' / name).read_bytes(), name)

    model_sha = digest(active)
    jar_sha = digest(jar)
    recorded = ''.join(f'{digest(path)}  {path.relative_to(root).as_posix()}\n'
                       for path in (staging / 'src.sha256', jar))
    require(recorded == (staging / 'sha256.txt').read_text(), f'frozen {version} JAR or sources changed')
    baseline = read('v081', 'runtime')
    manifest = read('v083', 'manifest')
    settings_path = root / 'server/jepa/settings.json'
    require(digest(settings_path) == '87411a4412c04344d1f6a3c640fa1ff0edb4bcc7584c0004f389182e9b896ef2',
            'settings differ from the 0.8.4 installation defaults')
    settings = json.loads(settings_path.read_bytes())
    require(settings['chance'] == 30 and settings['mode'] == 'FULL'
            and settings['profile'] == 'AUTO' and settings['budget'] == 48
            and settings['limit'] == 96 and settings.get('memory', 'OFF') == 'OFF'
            and settings.get('workers') is None, 'changed installation defaults')
    require(manifest['worlds'], 'empty collection manifest')
    training = read('v083', 'training')
    parity = read('v083', 'parity')
    candidate_sha = training['candidate_sha256']
    require(model_sha == baseline['model_sha256'] == training['active_sha256']
            and training['approved'] is False and candidate_sha != model_sha
            and training['v082_sha256'] == read('v082', 'training')['candidate_sha256']
            and parity['candidate_sha256'] == candidate_sha and parity['fixtures'] == training['fixtures'],
            'inconsistent training or parity reports')
    for collection in ('v081', 'v082', 'v083'):
        require(training['manifests'][collection] == digest(reports / collection / 'manifest.json'),
                f'{collection} manifest mismatch')
    for world in manifest['worlds']:
        require(world['runtime']['mods/nano.jar'] == baseline['jar_sha256']
                and world['runtime']['jepa/active.bin'] == model_sha, 'changed collection runtime')
    for name, expected in manifest['collector'].items():
        require(Path(name).name == name and digest(root / 'tools' / name) == expected, name)
    require(digest(root / 'training/exposure_metrics.py') == training['metrics_sha256'],
            'post-selection metrics source differs from the audited tool')
    require('training/exposure.py' in training['implementation_sha256'], 'missing selection code hash')
    for name, expected in training['implementation_sha256'].items():
        require(name.startswith(('tools/', 'training/')) and '..' not in Path(name).parts
                and digest(root / name) == expected, name)

    # The v0.8.3 hunt and v0.8.4 wolf and scale trials used the same audited
    # 0.8.4 JAR. The archived scale protocol predates the cow-only workload.
    historical_sha = '025189ae91f7b6f7a72b744f9ba9629168f2c02c14865d313ab9c097b084b6be'
    if tag == 'v084':
        require(jar_sha == historical_sha, 'expected the original 0.8.4 JAR')
    else:
        validate_social(jar_sha, model_sha)
    off, on, hunt = (read('v083', name) for name in ('hunt-off', 'hunt-on', 'hunt'))
    require(hunt['sha256'] == dict(jar=historical_sha, original=model_sha, candidate=candidate_sha)
            and hunt == hunt_report(off, on), 'hunt comparison mismatch')
    from wolf_transfer import summarize
    wolf = read('v084', 'wolf')
    require(wolf['jar_sha256'] == historical_sha and wolf['model_sha256'] == model_sha, 'wolf runtime mismatch')
    pairs = read('v084', 'wolf-pairs')
    regression = read('v084', 'wolf-regression')
    before, after = regression['before'], regression['after']
    if tag == 'v084':
        from wolf_transfer import protocol_sha
        require(wolf['protocol_sha256'] == protocol_sha(), 'use the original 0.8.4 project')
    require(pairs['jar_sha256'] == after['jar_sha256'] == historical_sha
            and pairs['protocol_sha256'] == after['protocol_sha256'] == wolf['protocol_sha256']
            and wolf['summary'] == summarize(wolf['groups']), 'wolf comparison mismatch')
    failed = next(row for row in before['samples'] if row.get('puppies') == '2')
    require(before['jar_sha256'] != historical_sha and after['puppies'] == 1
            and all(before[key] == after[key] for key in ('seed', 'case', 'scene', 'policy'))
            and failed['observation'] == after['observation']
            and int(failed['end_tick']) == int(after['start_tick']) + after['ticks'], 'wolf regression mismatch')
    current = read('v084', 'benchmark-current084')
    candidate = read('v084', 'benchmark-candidate084')
    require(current['jar_sha256'] == candidate['jar_sha256'] == historical_sha
            and current['version'] == candidate['version'] == '0.8.4'
            and current['model_sha256'] == model_sha and candidate['model_sha256'] == candidate_sha
            and read('v084', 'cost') == compare(current, candidate, model_gate=True), 'cost mismatch')

    # Select members from source paths. Server output, checkpoints and recordings
    # never enter the project through a recursive walk of server/ or build/.
    common = {'mods/nano.jar': jar, 'jepa/active.bin': active,
              'jepa/settings.json': settings_path}
    docs = {'README.md', 'RESULTS.md'}
    docs.update(name for name in project_files + research_tools if name.startswith('docs/'))
    docs.update(('docs/exposure.md', 'docs/hunt-search.md', 'docs/wolf-transfer.md'))
    historical = {path.relative_to(root).as_posix()
                  for folder in (reports, *(p for p in reports.glob('v0*') if p.name != 'v090'))
                  for path in folder.glob('*.json')}
    history = ''.join(f'{digest(root / name)}  {name}\n' for name in sorted(historical))
    require(hashlib.sha256(history.encode()).hexdigest() ==
            'b76a2e374fc0a59a62182f359339f5c2ca076d3c6e57141cef5620e74d203443',
            'historical reports differ from the 0.8.4 project')
    docs.update(historical)
    if tag == 'v090':
        docs.update(('docs/herd.md', 'docs/herd-window.md', 'docs/social-life.md', 'docs/social-cost.md'))
        docs.update(f'docs/benchmarks/v090/{name}.json' for name in V090_REPORTS)
    install = {**common, **{name: root / name for name in docs}}
    project = {f'nano/server/{name}': source for name, source in common.items()}
    files = docs | {'setup.sh', 'build.sh', 'test.sh', 'start.sh'}
    files.update(('.github/README.md', '.github/inference.png', '.github/tps.png'))
    files.update(npc_recordings())
    # Keep the training counter and the active Java parity fixture with the project.
    for name, expected in {
        'last.json': 'aa4e81a5d37f680140575adfe7289db467704cc43e7880dd9f3a84ab7129fe5a',
        '1797769274401.bin': model_sha,
        '1797769274401.parity': '08a58b25dc1143632f49ae27007d5c631f5f56242f5637f0d3254e04a2e5febe',
    }.items():
        report = root / 'server/jepa/reports' / name
        require(digest(report) == expected, f'invalid training baseline: {name}')
        files.add(report.relative_to(root).as_posix())
    files.update(name for name in project_files if name.startswith('tools/'))
    files.update(('tools/banks.py', 'tools/exposure.py', 'tools/hunt_report.py', 'tools/wolf_transfer.py'))
    files.update(path.relative_to(root).as_posix() for path in sources)
    support = set()
    for folder, extensions in [('training', {'.py'}),
                               ('tools/cloud', {'.java', '.json', '.sh'}), ('tests', {'.java', '.py'})]:
        support.update(path.relative_to(root).as_posix() for path in (root / folder).rglob('*')
                     if path.is_file() and path.suffix in extensions)
    if tag == 'v090':
        files.update(('tools/herd_benchmark.py', 'tools/herd_report.py', 'tools/herd_window.py',
                      'tools/social_life.py', 'tools/social_cost.py'))
        additions = {'tests/herd/HerdProbe.java', 'tests/test_herd.py', 'tests/test_herd_window.py',
                     'tests/test_social_cost.py', 'tests/SocialTest.java'}
        support.difference_update(additions)
        files.update(additions)
    # Only carry over the exact set of training, cloud and test paths shipped in 0.8.4.
    require(hashlib.sha256('\n'.join(sorted(support)).encode()).hexdigest() ==
            '71d971adf200e5a9546f4a1f53ecaad81f37c30e4551c53d1e66286a445d54d6',
            'unexpected training, cloud or test paths')
    files.update(support)
    project.update({f'nano/{name}': root / name for name in files})
    for name in ('nano.jar', 'src.sha256', 'sha256.txt'):
        project[f'nano/{staging.relative_to(root).as_posix()}/{name}'] = staging / name

    dest.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as directory:
        outputs = []
        for label, members in [('26.4', install), ('Project', project)]:
            path = dest / f'MC-JEPA-Nano-v{version}-{label}.zip'
            tmp = Path(directory) / path.name
            with zipfile.ZipFile(tmp, 'w') as archive:
                for name, source in sorted(members.items()):
                    require(source.is_file() and source.resolve() == source, f'invalid input: {name}')
                    info = zipfile.ZipInfo(name)
                    info.create_system = 3
                    mode = 0o755 if source.suffix == '.sh' else 0o644
                    info.external_attr = (0o100000 | mode) << 16
                    archive.writestr(info, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
            with zipfile.ZipFile(tmp) as archive:
                require(archive.testzip() is None and set(archive.namelist()) == set(members), path.name)
                for name, source in members.items():
                    require(archive.read(name) == source.read_bytes(), name)
            if path.exists() or path.is_symlink():
                require(not path.is_symlink() and digest(path) == digest(tmp), f'refusing to replace {path}')
            outputs.append((tmp, path, len(members)))
        for tmp, path, count in outputs:
            if not path.exists():
                os.link(tmp, path)
            print(path, count, path.stat().st_size, digest(path))


parser = argparse.ArgumentParser(description='The legacy default requires 0.8.1 sources and runtime.')
versions = parser.add_mutually_exclusive_group()
versions.add_argument('--research-v090', action='store_true',
                      help='build the 0.9.0 project and 26.4 mod with the audited delivery090 JAR')
versions.add_argument('--research-v084', action='store_true',
                      help='build the 0.8.4 project and 26.4 mod with the audited delivery084 JAR')
versions.add_argument('--research-v082', action='store_true',
                    help='build the 0.8.2 offline research project with the 0.8.1 runtime')
args = parser.parse_args()
if args.research_v090:
    package_delivery('0.9.0')
    raise SystemExit
if args.research_v084:
    if json.loads((root / 'src/fabric.mod.json').read_bytes()).get('version') != '0.8.4':
        parser.error('use --research-v084 in the original 0.8.4 project')
    package_delivery('0.8.4')
    raise SystemExit
if args.research_v082:
    package_research()
    raise SystemExit

# Check the source tree and installed JAR before opening either legacy ZIP for writing.
if json.loads((root / 'src/fabric.mod.json').read_bytes()).get('version') != '0.8.1':
    parser.error('legacy archives require the original 0.8.1 project. For 0.9.0 use --research-v090')
with zipfile.ZipFile(root / 'server/mods/nano.jar') as runtime:
    installed = json.loads(runtime.read('fabric.mod.json'))
source = json.loads((root / 'src/fabric.mod.json').read_bytes())
if installed.get('version') != '0.8.1' or source != installed:
    parser.error('legacy archives require matching 0.8.1 sources and JAR. For 0.8.4 use --research-v084')

dest.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(dest/'MC-JEPA-Nano-v0.8.1-26.4.zip','w',zipfile.ZIP_DEFLATED) as out:
    for name in ['server/mods/nano.jar','server/jepa/active.bin','server/jepa/settings.json','README.md','RESULTS.md','docs/survival.pdf','docs/skills.pdf','docs/performance.pdf','docs/inference.pdf','docs/memory-v07.md','docs/species-dataset.md','docs/species-training.md','docs/habitats.md','docs/food-search.md','docs/wolf-trial.md']:
        out.write(root/name,name.removeprefix('server/'))
    for report in sorted((root/'docs/benchmarks').glob('v0*/*.json')):
        if report.parent.name == 'v082':
            continue
        out.write(report,str(report.relative_to(root)))
with zipfile.ZipFile(dest/'MC-JEPA-Nano-v0.8.1-Project.zip','w',zipfile.ZIP_DEFLATED) as out:
    for name in project_files + research_tools:
        out.write(root/name,'nano/'+name)
    for base in ['docs/benchmarks','src','training','tools/cloud','tests','server/jepa/reports','server/jepa/data']:
        for path in sorted((root/base).rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts:continue
            if path.suffix=='.jep':
                raw=path.read_bytes()
                if raw[:4]!=b'JEP1' or (len(raw)-4)%1097 or any(raw[4::1097]):
                    raise ValueError('expected complete NPC-only experience')
            out.write(path,'nano/'+str(path.relative_to(root)))
for name,prefix in [('MC-JEPA-Nano-v0.8.1-26.4.zip',''),('MC-JEPA-Nano-v0.8.1-Project.zip','nano/server/')]:
    path=dest/name
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        assert not any(n.endswith(('candidate.bin','candidate.parity')) for n in archive.namelist())
        evidence='nano/docs/benchmarks/' if prefix else 'docs/benchmarks/'
        # Rebuilt JARs may carry different member timestamps. Check the included
        # reports against one another and the runtime model independently.
        def read_report(name):
            return json.loads(archive.read(evidence+'v081/'+name+'.json'))
        baseline=read_report('benchmark-current081')
        candidate=read_report('benchmark-multi081')
        training=read_report('training')
        model=hashlib.sha256(archive.read(prefix+'jepa/active.bin')).hexdigest()
        assert baseline['model_sha256']==training['active_sha256']==read_report('runtime')['model_sha256']==model
        assert candidate['jar_sha256']==baseline['jar_sha256']==read_report('runtime')['jar_sha256']
        assert read_report('face-owner')['jar_sha256']==baseline['jar_sha256']
        assert read_report('face-owner')['model_sha256']==model
        assert read_report('parity')['candidate_sha256']==training['candidate_sha256']
        assert read_report('parity')['fixtures']==training['fixtures']
        assert all(run['version']=='0.8.1' for run in [candidate, baseline])
        assert all(run['realtime']['final_stats'][k]=='off' for run in [candidate, baseline]
                   for k in ('food_search','wolf_skills'))
        assert candidate['model_sha256']==training['candidate_sha256'] and not training['approved']
        assert training['manifest_sha256']==hashlib.sha256(archive.read(evidence+'v081/manifest.json')).hexdigest()
        assert candidate['reload_trial']['rolled_back'] and candidate['reload_trial']['restored_sha256']==model
        assert candidate['reload_trial']['post_rollback_predictions']>0
        for name in ('comparison-off','comparison-on','food'):
            assert read_report(name)['sha256']==dict(jar=baseline['jar_sha256'],original=model,
                                                    candidate=candidate['model_sha256'])
        settings=json.loads(archive.read(prefix+'jepa/settings.json'))
        assert settings['chance']==30 and settings['mode']=='FULL'
        assert settings['profile']=='AUTO' and settings['budget']==48
        assert settings.get('workers') is None and settings['limit']==96
        assert settings.get('memory','OFF')=='OFF'
        buf=archive.read(prefix+'jepa/active.bin')
        magic,ver,crc=struct.unpack('>4sqI',buf[:16])
        assert magic==b'NAN2' and ver==1797769274401 and crc==zlib.crc32(buf[16:])
        with zipfile.ZipFile(io.BytesIO(archive.read(prefix+'mods/nano.jar'))) as jar:
            assert jar.testzip() is None and 'nano/Nano.class' in jar.namelist()
            assert {'nano/FoodSearch.class','nano/WolfChoice.class','nano/mixin/BreedPartner.class','nano/Inference.class','nano/Planner.class','nano/Scheduler.class','nano/Skills.class','nano/Goals.class','nano/Needs.class','nano/Goals$Goal.class','nano/Places.class','nano/CowMemory.class','nano/Vision$Scan.class','nano/SpatialCache.class','nano/Destination.class','nano/Terrain.class','nano/Villages.class','nano/PathMemo.class','nano/FloorCompatibility.class','nano/FlatFloor.class','nano/mixin/FlatFloorMixin.class','nano/mixin/MovementData.class','nano/mixin/NearbyMixin.class','nano/mixin/CollisionQueryMixin.class','nano/mixin/PathContextMixin.class','nano/mixin/WalkPathMixin.class','nano/mixin/PathTypeMixin.class','nano/mixin/SectionLookup.class','nano/LocalSteer.class','nano/mixin/SectionMixin.class','nano/mixin/SectionAccess.class'}.issubset(jar.namelist())
            assert json.loads(jar.read('fabric.mod.json'))['version']=='0.8.1'
            assert 'nano.mixins.json' in jar.namelist() and 'nano/mixin/MobMixin.class' in jar.namelist()
            print(json.loads(jar.read('fabric.mod.json'))['id'], 'model',ver)
        if prefix:
            rows=sum((f.file_size-4)//1097 for f in archive.infolist() if f.filename.endswith('.jep'))
            assert rows==133115
            print('rows',rows)
        print(path,len(archive.namelist()),path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())
