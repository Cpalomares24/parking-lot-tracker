import csv
import tempfile
import unittest
from pathlib import Path
from generate_parking_metadata import generate


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv = self.root / 'occupancy.csv'
        with self.csv.open('w', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(('SystemCodeNumber','Capacity','Occupancy','LastUpdated'))
            for i in range(10):
                writer.writerow((f'SYN_0000002A_{i+1:05d}', 100+i*10, 50, '2026-11-01 14:00:00'))
        self.out = self.root / 'metadata.sql'

    def test_sql_contains_v2_features(self):
        result = generate(self.csv, self.out)
        sql = self.out.read_text()
        self.assertEqual(result['lots'], 10)
        for table in ('lot_hours', 'lot_closure', 'lot_requirement', 'rate_plan', 'holiday', 'lot_special_hours'):
            self.assertIn('INSERT INTO '+table, sql)
        self.assertIn('COMMIT;', sql)
        self.assertNotIn('DELETE FROM', sql)
        self.assertNotIn('DROP TABLE', sql)

    def test_seeds_required_requirement_types_before_use(self):
        generate(self.csv, self.out)
        sql = self.out.read_text()
        seed = sql.index('INSERT INTO requirement_type (code,name,description)')
        permit = sql.index("('PERMIT','Permit required'")
        reserved = sql.index("('RESERVED','Reserved parking'")
        first_rule = sql.index('INSERT INTO lot_requirement')
        self.assertLess(seed, first_rule)
        self.assertLess(permit, first_rule)
        self.assertLess(reserved, first_rule)
        self.assertIn('ON DUPLICATE KEY UPDATE requirement_type_id=requirement_type_id;', sql)

    def test_deterministic(self):
        generate(self.csv, self.out, seed=17)
        original = self.out.read_bytes()
        generate(self.csv, self.out, seed=17, overwrite=True)
        self.assertEqual(original, self.out.read_bytes())

    def test_refuses_overwrite(self):
        generate(self.csv, self.out)
        with self.assertRaises(FileExistsError):
            generate(self.csv, self.out)

    def test_refuses_non_synthetic_codes(self):
        self.csv.write_text('SystemCodeNumber,Capacity,Occupancy,LastUpdated\nREAL,100,50,2026-11-01 14:00:00\n')
        with self.assertRaises(ValueError):
            generate(self.csv, self.out)

    def test_refuses_capacity_mismatch(self):
        with self.csv.open('a') as handle:
            handle.write('SYN_0000002A_00001,999,50,2026-11-01 15:00:00\n')
        with self.assertRaises(ValueError):
            generate(self.csv, self.out)


if __name__ == '__main__':
    unittest.main()
