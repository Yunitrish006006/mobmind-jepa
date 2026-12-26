"""Offline checks for the single-block social regression, using frozen fixture data."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import core_social as social


class CoreSocialTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = ROOT/'docs/benchmarks/v090'
        cls.windows = json.loads((root/'window.json').read_text())
        cls.herd = json.loads((root/'herd.json').read_text())['trials'][:3]

    def test_combined_probes_only_rename_main_entrypoint_and_output(self):
        sources = social.sources()
        main = sources['MainProbe.java'].replace('class MainProbe','class HerdProbe')
        main = main.replace('"mainprobe"', '"herdprobe"').replace('"main.json"', '"herd.json"')
        self.assertEqual(main, social.bench.PROBE.read_text())
        self.assertEqual(sources['HerdProbe.java'], social.windows.fixture())

    def test_control_counters_are_measured_in_both_phases(self):
        for trial in self.windows['trials']:
            mode, raw = trial['mode'], trial['stats']
            previous = social.check_activity(mode, raw)
            with self.assertRaises(ValueError):
                social.check_activity(mode, raw, previous)
            with self.assertRaises(ValueError):
                social.check_activity(mode, raw.replace('workers=0','workers=1'))
        with self.assertRaisesRegex(ValueError, 'social_alarms'):
            social.check_activity('off', self.windows['trials'][0]['stats'].replace(
                'social_alarms=0','social_alarms=1'))

    def test_response_requires_action_and_single_hop(self):
        for arm in self.herd:
            for row in arm['results']:
                social.check_response(row, arm['mode'])
        for mode, scenario, changes in [
                ('off','choice',dict(target=1)), ('familiar','choice',dict(x10=0)),
                ('familiar','reload',dict(restored=0)), ('alarm','forget',dict(contact={'0':0})),
                ('alarm','stranger',dict(alarm=2)), ('alarm','relay',dict(lastAlarm=21)),
                ('alarm','relay',dict(forwarded=2)), ('alarm','wolf',dict(x10=0)),
                ('alarm','pulse',dict(flee=2)), ('alarm','pain',dict(damage1=''))]:
            arm = next(t for t in self.herd if t['mode'] == mode)
            row = next(r for r in arm['results'] if r['test'] == scenario)
            with self.subTest(mode=mode, test=scenario), self.assertRaises(ValueError):
                social.check_response(dict(row, **changes), mode)

    def test_saturated_windows_are_not_comparable_even_when_pooled_rate_varies(self):
        summary = deepcopy(self.windows['summary'])
        self.assertEqual(social.sensitivity(summary)['comparable_windows'], ['15'])
        summary['alarm']['windows']['15']['anyHurt'] = 0
        self.assertEqual(social.sensitivity(summary)['comparable_windows'], [])
        summary['alarm']['received'] = 0
        with self.assertRaisesRegex(ValueError, 'window alarm'):
            social.sensitivity(summary)

    def test_missing_life_observations(self):
        with self.assertRaisesRegex(ValueError, 'missing life'):
            social.life_pairs('life_stage')


if __name__ == '__main__':
    unittest.main()
