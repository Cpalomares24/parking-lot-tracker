import csv
import tempfile
import unittest
from pathlib import Path
from generate_parking_data import generate


class GeneratorTests(unittest.TestCase):
    def test_counts_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate(Path(tmp) / 'out', lots=12, readings=24)
            self.assertEqual(result['readings'], 288)
            with result['occupancy'].open(newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 288)
            self.assertEqual(set(rows[0]), {'SystemCodeNumber', 'Capacity', 'Occupancy', 'LastUpdated'})
            self.assertEqual(len({r['SystemCodeNumber'] for r in rows}), 12)
            self.assertEqual(len({(r['SystemCodeNumber'], r['LastUpdated']) for r in rows}), 288)
            self.assertTrue(all(0 <= int(r['Occupancy']) <= int(r['Capacity']) for r in rows))

    def test_reproducibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = generate(Path(tmp) / 'a', seed=123)
            b = generate(Path(tmp) / 'b', seed=123)
            c = generate(Path(tmp) / 'c', seed=124)
            self.assertEqual(a['occupancy'].read_bytes(), b['occupancy'].read_bytes())
            self.assertNotEqual(a['occupancy'].read_bytes(), c['occupancy'].read_bytes())

    def test_rejects_overwrite_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            generate(out)
            with self.assertRaises(FileExistsError):
                generate(out)
            generate(out, overwrite=True)
            for kw in ({'lots': 0}, {'readings': -1}, {'interval': 0}, {'anomalies': 1.1}):
                with self.assertRaises(ValueError):
                    generate(Path(tmp) / 'bad', **kw)

    def test_anomalies_are_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate(Path(tmp) / 'out', lots=2, readings=40, anomalies=1)
            with result['occupancy'].open(newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertTrue(all(int(r['Occupancy']) < 0 or int(r['Occupancy']) > int(r['Capacity']) for r in rows))


if __name__ == '__main__':
    unittest.main()
