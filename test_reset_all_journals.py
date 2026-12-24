import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from reset_all_journals import reset


class ResetAllJournalsTest(unittest.TestCase):
    def test_backup_and_fresh_cutoff_preserve_unrelated_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'state'
            state.mkdir()
            source = state / 'signals.db'
            db = sqlite3.connect(source)
            for table in ('paper', 'cohorts', 'transitions', 'delivery', 'latest', 'candles'):
                db.execute(f'CREATE TABLE {table}(value TEXT)')
                db.execute(f'INSERT INTO {table} VALUES (?)', (table,))
            db.commit()
            db.close()
            (state / 'new_since_4h').write_text('100')
            backup = Path(folder) / 'backup.db'
            result = reset(state, backup, now=200)
            self.assertEqual(result['removed']['paper'], 1)
            self.assertEqual((state / 'new_since').read_text(), '200')
            self.assertFalse((state / 'new_since_4h').exists())
            with closing(sqlite3.connect(source)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM paper').fetchone()[0], 0)
                self.assertEqual(db.execute('SELECT count(*) FROM candles').fetchone()[0], 1)
            with closing(sqlite3.connect(backup)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute('SELECT count(*) FROM paper').fetchone()[0], 1)
            with self.assertRaises(ValueError):
                reset(state, backup, now=201)


if __name__ == '__main__':
    unittest.main()
