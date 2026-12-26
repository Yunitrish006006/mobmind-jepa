from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import steady_host as host

ROOT = Path(__file__).resolve().parents[2]
NS = 1_000_000_000


class HostDetailsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, name, value):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(value))

    def test_subset_uses_matching_cpu_rows_and_excludes_guest_fields(self):
        raw = ('cpu  12 0 0 15 2 0 0 1 9 0\n'
               'cpu0 6 0 0 4 0 0 0 0 3 0\n'
               'cpu1 1 0 0 7 1 0 0 1 1 0\n'
               'cpu2 5 0 0 4 1 0 0 0 5 0\nintr 7\n')
        with patch.object(Path, 'open', side_effect=lambda: StringIO(raw)):
            self.assertEqual(host.sample()[2:], (30,17))
            self.assertEqual(host.sample({0,2})[2:], (30,17,20,9))
            with self.assertRaisesRegex(ValueError, 'CPU mask'):
                host.sample({3})

    def test_count_package_once_and_handle_missing_readings(self):
        for cpu, package in [(3,0),(8,0),(9,1)]:
            path = f'devices/system/cpu/cpu{cpu}/'
            self.put(path+'topology/physical_package_id', package)
            self.put(path+'cpufreq/scaling_cur_freq', 1000000+cpu)
        prefix = 'class/hwmon/hwmon4/temp1_'
        self.put(prefix+'label','Package id 0')
        self.put(prefix+'input',90000)
        self.put(prefix+'crit',100000)
        self.put(prefix+'crit_alarm',0)
        counter = 'devices/system/cpu/cpu3/thermal_throttle/package_throttle_total_time_ms'
        self.put(counter,110)
        hardware = host.Hardware({9,8,3},sys=self.root)
        first = hardware.read()
        self.assertEqual(first['freq_khz'], [1000003,1000008,1000009])
        self.assertIsNone(first['limit_pct'])
        self.put(counter,120)
        self.put(prefix+'input',100000)
        second = hardware.read()
        report = host.hardware_summary([first,second])
        self.assertEqual(report['0'],dict(throttle_delta_ms=10,max_temp_mc=100000,
                                          critical_samples=1,alarm_samples=0))
        self.assertTrue(all(v is None for v in report['1'].values()))
        self.assertIsNone(host.hardware_summary([second,first])['0']['throttle_delta_ms'])
        self.put(counter,'unavailable')
        self.assertIsNone(host.hardware_summary([second,hardware.read()])['0']['throttle_delta_ms'])

    def test_three_windows_and_legacy_output(self):
        def execute(details):
            out = self.root / ('full.json' if details else 'legacy.json')
            rows = [(i*NS,i*NS,i*100,i*75,i*20,i*10) for i in range(181)]
            args = ['steady_host','--output',str(out)] + (['--details'] if details else [])
            with patch('sys.argv',args), patch.object(host,'sample',side_effect=rows), \
                    patch.object(host.time,'sleep'), patch.object(host.os,'sched_getaffinity',return_value={3,8}), \
                    patch.object(host,'Hardware') as probe:
                probe.return_value.read.return_value={'packages':{}}
                host.main()
                if not details:
                    probe.assert_not_called()
                self.assertEqual(probe.return_value.read.call_count,181 if details else 0)
                with self.assertRaises(FileExistsError):
                    host.main()
            return json.loads(out.read_text())
        legacy = execute(False)
        full = execute(True)
        details = full.pop('details')
        self.assertEqual(legacy,full)
        self.assertEqual(details['cpus'],[3,8])
        self.assertEqual(len(details['windows']),3)
        for window in details['windows']:
            self.assertEqual([p['mean_busy_pct'] for p in window['selected']],[50]*3)
            self.assertEqual([p['mean_busy_pct'] for p in window['overall']],[25]*3)
