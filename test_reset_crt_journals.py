import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import daily_crt
from market_monitor import CONFIG
from reset_crt_journals import cohort_key, reset


class CRTJournalReset(unittest.TestCase):
    def test_only_crt_histories_and_pending_alerts_are_cleared(self):
        with tempfile.TemporaryDirectory() as folder:
            state=Path(folder)
            db_path=state/'signals.db'
            backup=state/'private'/'before.db'
            current4=cohort_key('4h',CONFIG)
            current1=cohort_key('1d',daily_crt.CONFIG)
            older4='MEXC/4h/old-crt'
            dark='MEXC/4h/dark'
            db=sqlite3.connect(db_path)
            db.executescript('''CREATE TABLE cohorts(k TEXT PRIMARY KEY,started INTEGER);
                CREATE TABLE paper(k TEXT,symbol TEXT,setup TEXT,status TEXT,cursor INTEGER,body TEXT);
                CREATE TABLE transitions(symbol TEXT,setup TEXT,status TEXT,seen INTEGER,body TEXT);
                CREATE TABLE delivery(scope TEXT,symbol TEXT,setup TEXT,phase TEXT,stamp INTEGER,
                    body TEXT,state TEXT,root TEXT,latest TEXT);
                CREATE TABLE latest(symbol TEXT PRIMARY KEY,body TEXT);''')
            db.executemany('INSERT INTO cohorts VALUES (?,?)',[(k,100) for k in
                           (current4,current1,older4,dark)])
            db.executemany('INSERT INTO paper VALUES (?,?,?,?,?,?)',[
                (current4,'A','4h-1-1','TP',1,'{}'),
                (older4,'B','4h-2--1','SL',2,'{}'),
                (current1,'C','1d-3-1','Open',3,'{}'),
                (dark,'D','sweep-1h-4-1','Open',4,'{}')])
            db.executemany('INSERT INTO transitions VALUES (?,?,?,?,?)',[
                ('A','4h-1-1','Ready',1,'{}'),('C','1d-3-1','Ready',1,'{}'),
                ('D','sweep-1h-4-1','Ready',1,'{}')])
            db.executemany('INSERT INTO delivery VALUES (?,?,?,?,?,?,?,?,?)',[
                ('crt','A','4h-1-1','Ready',1,'{}','Queued',None,None),
                ('crt','C','1d-3-1','Ready',1,'{}','Sent',None,None),
                ('dark','D','sweep-1h-4-1','Ready',1,'{}','Queued',None,None)])
            db.execute('INSERT INTO latest VALUES (?,?)',('A',json.dumps({
                'active':[{'id':'4h-1-1'}],
                'daily':{'active':[{'id':'1d-3-1'}]},'price':10})))
            db.commit()
            db.close()
            result=reset(db_path,state,backup,now=200)
            self.assertEqual((result['removed'],result['dark_preserved']),(3,1))
            self.assertEqual((state/'new_since_4h').read_text(),'200')
            self.assertEqual((state/'new_since_1d').read_text(),'200')
            with closing(sqlite3.connect(db_path)) as db:
                self.assertEqual(db.execute('SELECT setup FROM paper').fetchall(),[('sweep-1h-4-1',)])
                self.assertEqual(db.execute('SELECT k FROM cohorts').fetchall(),[(dark,)])
                self.assertEqual(db.execute('SELECT setup FROM transitions').fetchall(),[('sweep-1h-4-1',)])
                self.assertEqual(db.execute('SELECT setup,state FROM delivery ORDER BY setup').fetchall(),
                                 [('1d-3-1','Sent'),('4h-1-1','Suppressed'),('sweep-1h-4-1','Queued')])
                latest=json.loads(db.execute('SELECT body FROM latest').fetchone()[0])
                self.assertEqual(latest['active'],[])
                self.assertEqual(latest['daily']['active'],[])
                self.assertEqual(latest['price'],10)
            with closing(sqlite3.connect(backup)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM paper').fetchone()[0],4)


if __name__=='__main__':
    unittest.main()
