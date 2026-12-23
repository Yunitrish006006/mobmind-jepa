from pathlib import Path
import hashlib,io,zipfile,json,struct,zlib

root=Path(__file__).resolve().parents[1]
dest=root/'build/release'
dest.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(dest/'MC-JEPA-Nano-v0.7.15-26.4.zip','w',zipfile.ZIP_DEFLATED) as out:
    for name in ['server/mods/nano.jar','server/jepa/active.bin','server/jepa/settings.json','README.md','RESULTS.md','docs/survival.pdf','docs/skills.pdf','docs/performance.pdf','docs/inference.pdf','docs/memory-v07.md','docs/species-dataset.md','docs/species-training.md']:
        out.write(root/name,name.removeprefix('server/'))
    for report in sorted((root/'docs/benchmarks').glob('v0*/*.json')):
        out.write(report,str(report.relative_to(root)))
with zipfile.ZipFile(dest/'MC-JEPA-Nano-v0.7.15-Project.zip','w',zipfile.ZIP_DEFLATED) as out:
    for name in ['README.md','RESULTS.md','docs/survival.pdf','docs/skills.pdf','docs/performance.pdf','docs/inference.pdf','docs/memory-v07.md','docs/species-dataset.md','docs/species-training.md','setup.sh','build.sh','test.sh','start.sh','server/mods/nano.jar',
                 'server/jepa/active.bin','server/jepa/settings.json','server/jepa/approved.bin','server/jepa/previous.bin',
                 'tools/movement_test.py','tools/movement_report.py','tools/compare_species.py','tools/skill_trial.py','tools/behavior_profile.py','tools/floor_compat.py','tools/behavior_benchmark.py','tools/terrain.py','tools/capture.py','tools/species_test.py','tools/rebirth_test.py','tools/chance_test.py','tools/needs_test.py','tools/skills_test.py','tools/tier_test.py','tools/async_test.py','tools/scale_test.py','tools/scale_compare.py','tools/spatial_benchmark.py','tools/navigation_test.py','tools/navigation_diagnosis.py','tools/completion_test.py','tools/survival_trials.py','tools/task_report.py','tools/SpatialProfile.java','tools/package_release.py',
                 'tools/perception_test.py','tools/places_test.py','tools/memory_benchmark.py','tools/memory_report.py','tools/memory_load.py','tools/search_probe.py','tools/capture_species.py','tools/species_dataset.py']:
        out.write(root/name,'nano/'+name)
    for base in ['docs/benchmarks','src','training','tools/cloud','tests','server/jepa/reports','server/jepa/data']:
        for path in sorted((root/base).rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts:continue
            if path.suffix=='.jep':
                raw=path.read_bytes()
                if raw[:4]!=b'JEP1' or (len(raw)-4)%1097 or any(raw[4::1097]):
                    raise ValueError('expected complete NPC-only experience')
            out.write(path,'nano/'+str(path.relative_to(root)))
for name,prefix in [('MC-JEPA-Nano-v0.7.15-26.4.zip',''),('MC-JEPA-Nano-v0.7.15-Project.zip','nano/server/')]:
    path=dest/name
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        assert not any(n.endswith(('candidate.bin','candidate.parity')) for n in archive.namelist())
        evidence='nano/docs/benchmarks/' if prefix else 'docs/benchmarks/'
        # Rebuilt JARs may carry different member timestamps. Check the included
        # reports against one another and the runtime model independently.
        baseline=json.loads(archive.read(evidence+'v0715/benchmark-stable0715.json'))
        assert baseline['model_sha256']==hashlib.sha256(archive.read(prefix+'jepa/active.bin')).hexdigest()
        for test in ['v0715/movement-totem.json','v0715/profile.json','v080/skill.json','v080/benchmark-species080.json']:
            assert json.loads(archive.read(evidence+test))['jar_sha256']==baseline['jar_sha256']
        assert not json.loads(archive.read(evidence+'v080/training.json'))['approved']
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
            assert {'nano/Inference.class','nano/Planner.class','nano/Scheduler.class','nano/Skills.class','nano/Goals.class','nano/Needs.class','nano/Goals$Goal.class','nano/Places.class','nano/CowMemory.class','nano/Vision$Scan.class','nano/SpatialCache.class','nano/Destination.class','nano/Terrain.class','nano/Villages.class','nano/PathMemo.class','nano/FloorCompatibility.class','nano/FlatFloor.class','nano/mixin/FlatFloorMixin.class','nano/mixin/MovementData.class','nano/mixin/NearbyMixin.class','nano/mixin/CollisionQueryMixin.class','nano/mixin/PathContextMixin.class','nano/mixin/WalkPathMixin.class','nano/mixin/PathTypeMixin.class','nano/mixin/SectionLookup.class','nano/LocalSteer.class','nano/mixin/SectionMixin.class','nano/mixin/SectionAccess.class'}.issubset(jar.namelist())
            assert json.loads(jar.read('fabric.mod.json'))['version']=='0.7.15'
            assert 'nano.mixins.json' in jar.namelist() and 'nano/mixin/MobMixin.class' in jar.namelist()
            print(json.loads(jar.read('fabric.mod.json'))['id'], 'model',ver)
        if prefix:
            rows=sum((f.file_size-4)//1097 for f in archive.infolist() if f.filename.endswith('.jep'))
            assert rows==133115
            print('rows',rows)
        print(path,len(archive.namelist()),path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())
