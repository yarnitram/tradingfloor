import sqlite3
import unittest
import tempfile
from pathlib import Path

from scan_health import history
from market_alerts import Alerts


class Health(unittest.TestCase):
    def test_empty_and_boundary(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        self.assertEqual(history(db)['count'],0)
        for i in range(20):
            stats=history(db,(1000+i,282+i,2.4,643,5))
        self.assertEqual(stats['p95'],300)
        self.assertEqual(stats['over'],1)
        self.assertEqual(stats['mean'],291.5)
        self.assertEqual(len(stats['recent']),12)

    def test_bound_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'timing.db'
            db=sqlite3.connect(path)
            try:
                history(db)
                db.executemany('INSERT INTO scan_times VALUES(?,?,?,?,?)',
                               [(i,100,10,643,5) for i in range(300)])
                history(db,(301,120,10,643,5))
            finally:
                db.close()
            db=sqlite3.connect(path)
            try:
                self.assertEqual(db.execute('SELECT count(*) FROM scan_times').fetchone()[0],288)
                self.assertEqual(history(db)['recent'][0][0],301)
            finally:
                db.close()

    def test_depth(self):
        alerts=Alerts(lambda *args:None)
        self.addCleanup(alerts.db.close)
        self.assertEqual(alerts.depth(),0)
        alerts.submit([dict(symbol='A',id=1)]*2)
        self.assertEqual(alerts.depth(),1)
