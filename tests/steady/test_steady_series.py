"""Exercise restart and scoring with the real audit and a fake steady_test child."""
from contextlib import redirect_stderr, redirect_stdout
import fcntl
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tests.steady.test_steady_report import run
from tools import steady_series as series


class TestSeries(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=series.ROOT)
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.output = self.root/'results'
        self.base = self.root/'base.jar'
        self.base.write_bytes(b'base')
        self.candidate = self.root/'candidate.jar'
        with zipfile.ZipFile(self.candidate, 'w') as jar:
            jar.writestr('fabric.mod.json', '{"version":"0.9.2"}')
        (self.root/'jepa').mkdir()
        self.model = self.root/'jepa/active.bin'
        self.model.write_bytes(b'model')
        (self.root/'jepa/settings.json').write_text('{}')
        self.enterContext(patch.object(series, 'SERVER', self.root))
        self.enterContext(patch.object(series.report, 'BASE', series.digest(self.base)))
        self.enterContext(patch.object(series.report, 'MODEL', series.digest(self.model)))
        self.plan = series.inputs(self.base, self.candidate)
        self.child = self.enterContext(patch.object(series.subprocess, 'run', side_effect=self.launch))
        self.labels = ['control1', 'candidate1', 'control2', 'candidate2', 'control3', 'candidate3']
        self.order = []
        self.interrupt = None
        self.miss = None
        self.change = {}

    def launch(self, cmd, **options):
        args = dict(zip(cmd[3::2], cmd[4::2]))
        label, raw = args['--label'], args['--output']
        i = self.labels.index(label)
        self.assertEqual(args['--seconds'], '600')
        self.assertEqual(args['--jar'], self.candidate if i % 2 else self.base)
        self.assertTrue(options['check'])
        self.assertFalse(raw.exists() or raw.with_suffix('.log').exists())
        self.order.append(label)
        raw.with_suffix('.log').write_text('log')
        if label == self.interrupt:
            raw.write_text('{"runs":[')
            raise subprocess.CalledProcessError(1, cmd)
        data = run(i)
        data.update(label=label, version=self.plan['versions'][i % 2], model_sha256=self.plan['model'],
                    jar_sha256=self.plan['jars'][i % 2], probe_sources=self.plan['sources'])
        if i % 2:
            data['steady']['initial_stats']['floor_section_scans'] = '1'
            data['steady']['final_stats']['floor_section_scans'] = '123'
        if label == self.miss:
            data['steady']['minutes'][0]['max_gap'][0] = 62
        if i == 1:
            data.update(self.change)
        raw.write_text(json.dumps(data))

    def invoke(self, expected):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = series.main(['--baseline', str(self.base), '--candidate', str(self.candidate),
                                  '--output', str(self.output)])
        self.assertEqual(status, expected, stderr.getvalue())
        if status == 2:
            self.assertEqual(stdout.getvalue(), '')
            return stderr.getvalue()
        return json.loads(stdout.getvalue())

    def test_order_and_completed_series_recomputed_from_raw(self):
        self.assertTrue(self.invoke(0)['performance_pass'])
        self.assertEqual(self.order, self.labels)
        with patch.object(series.report, 'gate', wraps=series.report.gate) as gate:
            self.assertTrue(self.invoke(0)['performance_pass'])
            gate.assert_called_once()
        (self.output/'006-candidate3/candidate3.json').write_text('{}')
        self.assertIn('raw data changed', self.invoke(2))
        self.assertEqual(self.order, self.labels)

    def test_interruption_retains_poor_trial_and_partial_files(self):
        self.miss = 'candidate1'
        self.interrupt = 'control2'
        self.invoke(2)
        self.assertEqual(self.order, self.labels[:3])
        files = {p:p.read_bytes() for p in self.output.rglob('*') if p.is_file()}
        self.interrupt = None
        result = self.invoke(1)
        self.assertFalse(result['performance_pass'])
        self.assertTrue(result['pairs'][0]['failures'])
        self.assertEqual(self.order, self.labels[:3] + self.labels[2:])
        for path, contents in files.items():
            self.assertEqual(path.read_bytes(), contents)

    def test_reject_changed_inputs_even_before_first_completed_pair(self):
        self.interrupt = 'candidate1'
        self.invoke(2)
        for path in (self.base, self.candidate, self.model):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b'changed')
                self.invoke(2)
                path.write_bytes(original)
        self.assertEqual(self.order, self.labels[:2])

    def test_reject_wrong_raw_metadata_before_starting_another_round(self):
        for key, value in [('probe_sha256', '1'*64), ('probe_sources', {}), ('model_sha256', '2'*64),
                           ('jar_sha256', '3'*64), ('label', 'candidate2')]:
            with self.subTest(key=key):
                self.output = self.root/key
                self.order.clear()
                self.change = {key:value}
                self.invoke(2)
                self.invoke(2)
                self.assertEqual(self.order, self.labels[:2])

    def test_nonempty_directory_and_gaps_never_launch(self):
        self.output.mkdir()
        stray = self.output/'old.log'
        stray.write_text('keep')
        self.invoke(2)
        self.assertEqual(stray.read_text(), 'keep')
        self.child.assert_not_called()
        self.output = self.root/'other'
        self.interrupt = 'control2'
        self.invoke(2)
        (self.output/'002-candidate1').rename(self.output/'004-candidate2')
        self.assertIn('missing or unexpected attempt', self.invoke(2))
        self.assertEqual(self.order, self.labels[:3])

    def test_failed_shutdown_cannot_discard_completed_measurement(self):
        def failed(cmd, **options):
            self.launch(cmd, **options)
            raise subprocess.CalledProcessError(1, cmd)

        self.child.side_effect = failed
        self.invoke(2)
        self.assertIn('unconfirmed complete trial', self.invoke(2))
        self.assertEqual(self.order, ['control1'])

    def test_concurrent_writer_does_not_start(self):
        self.output.mkdir()
        lock = os.open(self.output, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        self.invoke(2)
        self.child.assert_not_called()
        self.assertFalse(any(self.output.iterdir()))


if __name__ == '__main__':
    unittest.main()
