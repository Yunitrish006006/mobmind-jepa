import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools import species_dataset as ds


def sample(code, seed, hurt):
    obs = [1., 1.] + [0.] * 6
    obs = obs * 15 + [.1, .03, 0., 1., float(code != 6), 0., 0., 0.]
    future = obs.copy()
    action = [0.] * 16
    if code == 5:
        action[4] = 1.
        future[124] = 0.
    if hurt:
        future[123] = .9
    return ds.cap.ROW.pack(code, seed, *obs, *action, *future)


class DatasetTest(unittest.TestCase):
    def setUp(self):
        # Test doubles only. Keep temporary worlds inside this checkout.
        self.build = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ds.cap.ROOT)))
        self.enterContext(patch.object(ds, 'BUILD', self.build))

    def fixture(self, split, events=5, moved=True):
        seed = ds.SEEDS[split]
        folder = self.build / split
        data = folder / 'jepa/data'
        data.mkdir(parents=True)
        ds.write(folder / 'jepa/settings.json', ds.SETTINGS)
        (folder / 'server.properties').write_text(
            f'level-seed={seed}\nserver-ip=127.0.0.1\nserver-port=25570\n')
        (folder / 'mods').mkdir()
        for file in ('server.jar', 'mods/nano.jar', 'mods/fabric-api.jar'):
            (folder / file).write_bytes(b'test')
        (folder / 'jepa/active.bin').write_bytes(b'NAN2' + struct.pack('>q', 1) + bytes(62476))
        log = ''
        for i, scene in enumerate(ds.SCENES, 1):
            rows = bytearray(b'JEP2')
            for code in ds.cap.SOURCES:
                for j in range(10):
                    row = sample(code, seed, scene.endswith('damage') and j < events)
                    if not moved and code == 5:
                        row = bytearray(row)
                        struct.pack_into('>f', row, 9 + 132 * 4, 0.)
                    rows.extend(row)
            (data / (scene + '.jep')).write_bytes(rows)
            log += ''.join(f'The game time is {i*1000 + j*ds.STEP} tick(s)\n'
                           for j in range(ds.PULSES + 2))
            log += (f'[JEPA] collect stop actors=6 rows={i*60} dropped=0 model=1/planner '
                    'workers=0 submitted=0\n')
        (folder / f'{seed}.log').write_text(log)
        path = folder / 'split.json'
        ds.write(path, ds.describe(folder, split, 25570))
        return path

    def test_merge(self):
        paths = [self.fixture(k) for k in ds.SEEDS]
        result = ds.verify(paths[::-1])
        manifest = json.loads(result.read_text())
        self.assertEqual(len(list(result.parent.glob('*/*.jep'))), 12)
        self.assertEqual(len({*ds.SEEDS.values(), ds.RESERVED}), 4)
        for split, entry in manifest['splits'].items():
            self.assertEqual(entry['plan']['seed'], ds.SEEDS[split])
            self.assertEqual(entry['totals']['slime']['damage_events'], 10)
            self.assertEqual(entry['totals']['bat']['no_damage'], 30)
            self.assertEqual(len({tuple(a['center']) for a in entry['plan']['actors'].values()}), 6)

    def test_insufficient_per_species(self):
        with self.assertRaisesRegex(ValueError, 'coverage'):
            self.fixture('train', events=4)
        with self.assertRaisesRegex(ValueError, 'coverage'):
            self.fixture('valid', events=6)
        with self.assertRaisesRegex(ValueError, 'movement for slime'):
            self.fixture('test', moved=False)

    def test_duplicate_tamper_and_wrong_world(self):
        p = self.fixture('train')
        with self.assertRaisesRegex(ValueError, 'repeated'):
            ds.verify([p, p, p])
        original = p.read_text()
        p.write_text(original.replace('"dropped": 0', '"dropped": 1'))
        with self.assertRaisesRegex(ValueError, 'manifest mismatch'):
            ds.verify([p])
        p.write_text(original)
        file = p.parent / 'jepa/data/flat-control.jep'
        raw = bytearray(file.read_bytes())
        struct.pack_into('>q', raw, 5, ds.RESERVED)
        file.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'expected seed'):
            ds.verify([p])

    def test_wrong_clock(self):
        folder = self.fixture('train').parent
        log = folder / f'{ds.SEEDS["train"]}.log'
        log.write_text(log.read_text().replace('is 1030 tick', 'is 1031 tick'))
        with self.assertRaisesRegex(ValueError, 'timing'):
            ds.describe(folder, 'train', 25570)

    def test_reject_drops_and_changed_runtime(self):
        paths = [self.fixture(k) for k in ds.SEEDS]
        p = paths[0]
        (p.parent / 'mods/nano.jar').write_bytes(b'other')
        p.write_text(json.dumps(ds.describe(p.parent, 'train', 25570)))
        with self.assertRaisesRegex(ValueError, 'runtime'):
            ds.verify(paths)
        log = p.parent / f'{ds.SEEDS["train"]}.log'
        log.write_text(log.read_text().replace('dropped=0', 'dropped=1'))
        with self.assertRaisesRegex(ValueError, 'recorder mismatch'):
            ds.verify(paths)
