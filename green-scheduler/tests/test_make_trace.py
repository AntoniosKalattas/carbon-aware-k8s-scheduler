"""Test the Electricity Maps -> replay trace converter on small synthetic CSVs."""
import csv
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('make_trace', ROOT / 'carbon/make_trace.py')
make_trace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(make_trace)
CONF_SPEC = importlib.util.spec_from_file_location(
    'carbon_configure_mt', ROOT / 'green-plugin/scripts/configure.py')
configure = importlib.util.module_from_spec(CONF_SPEC)
CONF_SPEC.loader.exec_module(configure)

HEADER = ['Datetime (UTC)', 'Country', 'Zone name', 'Zone id',
          'Carbon intensity gCO₂eq/kWh (direct)', 'Carbon intensity gCO₂eq/kWh (Life cycle)',
          'Carbon-free energy percentage (CFE%)', 'Renewable energy percentage (RE%)',
          'Data source', 'Data estimated', 'Data estimation method']


def write_zone(directory, zone, values, estimated=()):
    path = Path(directory) / f'snapshots_test_{zone}-2024-hourly.csv'
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        for (when, lca) in values:
            w.writerow([when, zone, zone, zone, lca * 0.8, lca, '', '', 'test',
                        'true' if when in estimated else 'false', ''])
    return path


def hours(day):
    return [f'{day}T{h:02d}:00:00.000000' for h in range(24)]


class MakeTraceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        # Day 1: Greece lowest except hours 8-11 (Italy lowest) -> 2 changes.
        # Day 2: Greece always lowest -> 0 changes (must not be chosen).
        cy = [(t, 900) for t in hours('2024-03-01') + hours('2024-03-02')]
        gr = [(t, 100 if not 8 <= int(t[11:13]) <= 11 else 400) for t in hours('2024-03-01')]
        gr += [(t, 100) for t in hours('2024-03-02')]
        it = [(t, 300) for t in hours('2024-03-01') + hours('2024-03-02')]
        write_zone(self.dir, 'CY', cy)
        write_zone(self.dir, 'GR', gr)
        write_zone(self.dir, 'IT', it)

    def tearDown(self):
        self.tmp.cleanup()

    def test_converts_selected_day_to_trace_schema(self):
        out = make_trace.main(['--input-dir', str(self.dir), '--out-dir', str(self.dir)])
        self.assertEqual(out.name, 'electricitymaps-2024-03-01.csv')
        rows = list(csv.DictReader(out.read_text().splitlines()))
        self.assertEqual(list(rows[0]), ['timestamp', 'region', 'carbon_gco2_per_kwh', 'source'])
        self.assertEqual(len(rows), 72)
        self.assertEqual({r['region'] for r in rows}, {'cyprus', 'greece', 'italy'})
        self.assertEqual(rows[0]['timestamp'], '2024-03-01T00:00:00Z')
        self.assertIn('Electricity Maps', rows[0]['source'])
        self.assertIn('lifecycle', rows[0]['source'])
        greece_9 = next(r for r in rows if r['timestamp'] == '2024-03-01T09:00:00Z' and r['region'] == 'greece')
        self.assertEqual(float(greece_9['carbon_gco2_per_kwh']), 400)
        # The output is accepted by the scheduler's trace loader.
        regions, prov = configure.carbon_snapshot(out, '2024-03-01T09:00:00Z')
        self.assertEqual(regions['italy']['carbon'], 300)
        self.assertTrue(all(d['status'] == 'trace' for d in prov['regions'].values()))

    def test_direct_column_and_requested_day(self):
        out = make_trace.main(['--input-dir', str(self.dir), '--out-dir', str(self.dir),
                               '--column', 'direct', '--day', '2024-03-02'])
        rows = list(csv.DictReader(out.read_text().splitlines()))
        self.assertEqual(float(rows[0]['carbon_gco2_per_kwh']), 720)  # 900 * 0.8
        self.assertIn('direct', rows[0]['source'])

    def test_estimated_or_incomplete_days_are_rejected(self):
        write_zone(self.dir, 'IT', [(t, 300) for t in hours('2024-03-01') + hours('2024-03-02')],
                   estimated={'2024-03-01T05:00:00.000000'})
        data = make_trace.load_all(sorted(self.dir.glob('*-2024-hourly.csv')),
                                   make_trace.COLUMNS['lifecycle'])
        self.assertFalse(make_trace.complete(data, '2024-03-01'))
        with self.assertRaises(ValueError):
            make_trace.choose_day(data, configure.POWER_PROFILES['documented'])

    def test_rejects_missing_zone(self):
        (self.dir / 'snapshots_test_IT-2024-hourly.csv').unlink()
        with self.assertRaises(ValueError):
            make_trace.load_all(sorted(self.dir.glob('*-2024-hourly.csv')),
                                make_trace.COLUMNS['lifecycle'])


if __name__ == '__main__':
    unittest.main()
