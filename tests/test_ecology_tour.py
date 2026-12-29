"""Keep the playable tour in sync with the mod and its non-op command surface."""
import io
import json
from pathlib import Path
import re
import unittest
from zipfile import ZipFile

from tools import tour


class TourTest(unittest.TestCase):
    def test_coverage(self):
        source=(Path(__file__).resolve().parents[1]/'src/nano/Species.java').read_text()
        names=re.findall(r'^    (\w+)\(EntityTypes\.',source,re.M)
        self.assertCountEqual(tour.KINDS,[name.lower() for name in names])
        self.assertEqual(len(set(map(tour.spot,range(len(names))))),48)
        self.assertEqual(len(names),48)

    def test_ice_repair_matches_built_water(self):
        # Independent of the water inventory used by the migration. Include
        # shorelines and irrigation channels, but never the strider lava.
        surfaces=[]
        for i,kind in enumerate(tour.KINDS):
            for cmd in tour.station(i,kind):
                if cmd.startswith('fill ') and cmd.endswith(' water'):
                    x,_,z,x2,y,z2=map(int,cmd.split()[1:7])
                    surfaces.append((x,y,z,x2,z2))
        self.assertEqual(len(surfaces),16)
        protect=list(tour.protect_pools())
        self.assertEqual(len(protect),2*len(surfaces)+1)
        for i,(x,y,z,x2,z2) in enumerate(surfaces):
            self.assertEqual(protect[i*2],
                             f'fillbiome {x} {y} {z} {x2} {y+1} {z2} minecraft:plains')
            self.assertEqual(protect[i*2+1],
                             f'fill {x} {y} {z} {x2} {y} {z2} minecraft:water replace minecraft:ice')
        functions=dict(tour.functions())
        self.assertIn('function safari:pools/protect',functions['build'])
        self.assertFalse(any('pools/' in cmd for cmd in functions['tick']))

    def test_links(self):
        data=io.BytesIO()
        tour.write_pack(data)
        with ZipFile(data) as pack:
            files=set(pack.namelist())
            self.assertEqual(len(files),len(pack.namelist()))
            for path in files:
                for name in re.findall(rb'function safari:([a-z0-9_/]+)',pack.read(path)):
                    self.assertIn('data/safari/function/'+name.decode()+'.mcfunction',files)
            rows=pack.read('data/safari/function/menu.mcfunction').decode().splitlines()
            entries=[part for row in rows for part in json.loads(row.removeprefix('tellraw @s '))['extra']
                     if isinstance(part,dict) and 'translate' in part]
            self.assertEqual(len(entries),48)
            controls=[part['click_event']['command'] for row in rows
                      for part in json.loads(row.removeprefix('tellraw @s '))['extra']
                      if isinstance(part,dict) and 'click_event' in part and part['click_event']['command'].startswith('/jepa ')]
            self.assertEqual(controls,['/jepa lock','/jepa unlock','/jepa hud'])
            for i,part in enumerate(entries):
                self.assertEqual(part['translate'],'entity.minecraft.'+tour.KINDS[i])
                self.assertEqual(part['click_event'],dict(action='run_command',command=f'/trigger safari set {i+10}'))


class PlayServerTest(unittest.TestCase):
    def test_port_after_online_shutdown(self):
        import socket
        from tools import play

        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            server.bind(('127.0.0.1',0))
            port=server.getsockname()[1]
            server.listen()
            with self.assertRaises(OSError):
                play.check_port(port)
            with socket.create_connection(server.getsockname(),timeout=2) as client:
                conn,_=server.accept()
                conn.close()
                self.assertEqual(client.recv(1),b'')
        play.check_port(port)

    def test_private_world_and_restart(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tools import play

        with TemporaryDirectory(dir=play.ROOT/'build') as tmp:
            root=Path(tmp)
            src=root/'server'
            home=root/'play'
            (src/'libraries').mkdir(parents=True)
            (src/'eula.txt').write_text('eula=false\n')
            jar=root/'candidate.jar'
            jar.write_bytes(b'candidate')
            for filename in ('server.jar','fabric-server-launch.jar','mods/fabric-api.jar','jepa/active.bin'):
                (src/filename).parent.mkdir(parents=True,exist_ok=True)
                (src/filename).write_bytes(b'fixture')
            with patch.object(play,'SERVER',src):
                with self.assertRaises(RuntimeError):
                    play.prepare(home,jar,25565)
                self.assertFalse(home.exists())
                (src/'eula.txt').write_text('eula=true\n')
                with self.assertRaises(RuntimeError):
                    play.prepare(src,jar,25565)
                play.prepare(home,jar,25565)
                world=home/'field/level.dat'
                world.write_bytes(b'untouched')
                settings=home/'jepa/settings.json'
                self.assertEqual(json.loads(settings.read_text())['mode'],'FULL')
                settings.write_text('{"mode":"TEST"}')
                play.prepare(home,jar,25565)
                self.assertEqual(world.read_bytes(),b'untouched')
                self.assertEqual(json.loads(settings.read_text())['mode'],'TEST')
                props=dict(line.split('=',1) for line in (home/'server.properties').read_text().splitlines())
                for k,v in {'server-ip':'127.0.0.1','online-mode':'true','enable-rcon':'false',
                            'max-players':'1','level-name':'field','sync-chunk-writes':'false'}.items():
                    self.assertEqual(props[k],v)
                self.assertFalse((src/'mods/nano.jar').exists())
                self.assertEqual((home/'mods/nano.jar').read_bytes(),jar.read_bytes())
                with ZipFile(home/'field/datapacks/mobmind.zip') as pack:
                    self.assertIsNone(pack.testzip())


class RecordedPlayTest(unittest.TestCase):
    def test_stations_and_worlds(self):
        folder=Path(__file__).resolve().parents[1]/'docs/benchmarks/v103'
        runs={p.stem:json.loads(p.read_text()) for p in folder.glob('*.json')}
        self.assertEqual(set(runs),{k+'-10201-model' for k in ('water','land','nether','tour','grass')})
        for key in ('jar_sha256','server_sha256','model_sha256','driver_sha256'):
            self.assertEqual(len({r[key] for r in runs.values()}),1)
        self.assertTrue(all(r['passed'] for r in runs.values()))
        demo=runs['tour-10201-model']['result']
        self.assertEqual(demo['pools'],dict(control='ice',after_upgrade='water',forced_chunks_preserved=True))
        self.assertEqual(len(demo['selected']),demo['labels'])
        self.assertEqual(sum(demo['selected'].values()),demo['managed'])
        self.assertEqual(demo['labels'],48)
        self.assertEqual(demo['entry'],demo['wrap'])
        self.assertEqual(demo['entry']['creative'],'true')
        self.assertEqual(demo['wild']['creative'],'false')
        water=runs['water-10201-model']
        self.assertEqual(set(water['result']['buckets']['original']['entities']),
                         set(water['reloaded']['released']['entities']))
        self.assertEqual(water['reloaded']['copy']['nutrition'],'0')
