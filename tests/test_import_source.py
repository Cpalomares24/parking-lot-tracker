"""Source-label regression tests without requiring a live MySQL server."""
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import sys

try:
    import mysql.connector
except ModuleNotFoundError:
    sys.modules["mysql"] = MagicMock()
    sys.modules["mysql.connector"] = MagicMock()

import import_data


class ImportSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.csv_path = Path(self.tmp.name) / 'readings.csv'
        with self.csv_path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['SystemCodeNumber', 'Capacity', 'Occupancy', 'LastUpdated'])
            writer.writerow(['SYN_TEST_001', 100, 25, '2026-11-01 14:00:00'])

    def run_import(self, source=None):
        conn = MagicMock()
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = None
        cursor.lastrowid = 12
        cursor.rowcount = 1
        with patch.object(import_data, 'connect', return_value=conn):
            result = (import_data.import_csv(self.csv_path) if source is None
                      else import_data.import_csv(self.csv_path, source=source))
        inserts = [(call.args[0], call.args[1]) for call in cursor.execute.call_args_list
                   if 'INSERT INTO occupancy_reading' in call.args[0]]
        self.assertEqual(len(inserts), 1)
        self.assertIn('source', inserts[0][0])
        self.assertEqual(result['readings_added'], 1)
        conn.commit.assert_called_once()
        conn.close.assert_called_once()
        return inserts[0][1][-1]

    def test_default_source_unchanged(self):
        self.assertEqual(self.run_import(), 'UCI_BHAM_2016')

    def test_explicit_synthetic_source(self):
        self.assertEqual(self.run_import('SYNTHETIC'), 'SYNTHETIC')

    def test_invalid_source_rejected_before_connection(self):
        for value in ['', ' ', 'x' * 33, None, 12]:
            with self.subTest(value=value), patch.object(import_data, 'connect') as connect:
                with self.assertRaises(ValueError):
                    import_data.import_csv(self.csv_path, source=value)
                connect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
