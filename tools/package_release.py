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


def package_research():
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

    # Only the original six JEP1 files belong in this package.
    old_data = {
        '1797759790000': '87e29c96be495539bcc4ecaa5f6c148d56800870337166cb9db554d5f6afc0be',
        '1797759819147': 'c28b933d088e6802d3db3d9661831691b2fc1c162c764c3fd520eaee832a261b',
        '1797759856089': '7f340a7d3f50594ee7de28ff70c8d0e7c7d8f24f9ef67e028d8e90fe625aa60b',
        '1797759947174': 'e40d9a4d10c707412c31f1ca00477b7356cce85003e954557583772579d3a782',
        '1797759899935': 'a1264aa6e5c0d47e9912105b06cb6fff7bf68b8f6ab1462f48a8fca8390e7a08',
        '1797760006343': '3f472594967d51f0f575f293a7e9215124c46e31688f3814f98a181db464a5fc',
    }
    members = set(project_files + research_tools + research_reports +
                  ['.github/README.md', '.github/inference.png', '.github/tps.png',
                   'training/banks.py', 'tests/test_banks.py', 'tests/test_training_banks.py'])
    for stem, expected in old_data.items():
        name = f'server/jepa/data/{stem}.jep'
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'{name} does not match the original NPC-only data')
        members.add(name)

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


parser = argparse.ArgumentParser()
parser.add_argument('--research-v082', action='store_true',
                    help='build the 0.8.2 offline research project with the 0.8.1 runtime')
if parser.parse_args().research_v082:
    package_research()
    raise SystemExit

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
