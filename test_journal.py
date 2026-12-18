import sqlite3
import unittest
from unittest.mock import patch
import paper_journal as j
from engine import Bar


class Journal(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.c = j.initialize(self.db, {}, 100)
        self.t = dict(id='x', side=1, ready=300, expires=1200, levels=dict(entry=10, sl=9, tp=13))
        self.fill = Bar(300,11,11,10,10)
        self.win = Bar(600,10,13,10,12)

    def run_scan(self, bars, now=900, symbol='A'):
        return j.record(self.db,self.c,symbol,[self.t],bars,now)

    def stats(self):
        return j.report(self.db,self.c,1000)

    def test_restart_and_rollout(self):
        self.run_scan([self.fill])
        self.assertEqual(j.initialize(self.db,{},900),self.c)
        j.record(self.db,self.c,'A',[],[self.win],900)
        self.assertFalse(self.run_scan([self.fill,self.win]))
        self.assertEqual(self.stats()['gross'],3)
        self.assertEqual(self.stats()['rate'],100)
        self.assertFalse(j.report(self.db,j.initialize(self.db,{'v':2},950),1000)['counts'])

    def test_ambiguity_and_denominator(self):
        self.run_scan([self.fill,self.win])
        self.run_scan([Bar(300,10,11,8,9)],symbol='B')
        self.run_scan([Bar(300,11,13,10,10)],symbol='C')
        self.run_scan([self.fill,Bar(600,10,14,8,11)],symbol='D')
        self.assertEqual(self.stats()['counts'],dict(TP=1,SL=1,Ambiguous=2))
        self.assertEqual(self.stats()['rate'],50)
        self.assertEqual(self.stats()['gross'],2)

    def test_gap_baseline_and_partial(self):
        self.run_scan([self.win])
        self.run_scan([self.fill],450,'B')
        self.t['ready']=0
        self.run_scan([self.fill],600,'C')
        self.assertEqual(self.stats()['counts'],dict(Gap=1,Ready=1))
        self.assertIsNone(self.stats()['rate'])

    def test_expiry(self):
        self.t['expires']=600
        self.run_scan([Bar(300,11,12,11,11),self.win])
        self.assertEqual(self.stats()['counts'],dict(Expired=1))

    def test_short(self):
        self.t.update(side=-1,levels=dict(entry=10,sl=11,tp=7))
        self.run_scan([Bar(300,9,10,9,10),Bar(600,10,10,7,8)])
        self.assertEqual(self.stats()['counts'],dict(TP=1))

    @patch.dict('os.environ',{'TFMARKET_DISCORD_WEBHOOK':''})
    @patch('urllib.request.build_opener')
    def test_digest(self, opener):
        events=self.run_scan([self.fill,self.win])
        self.assertEqual(j.digest(events,900,'Waiting'),'Off')
        j.os.environ['TFMARKET_DISCORD_WEBHOOK']='https://discord.com/api/webhooks/123/dummy'
        self.assertEqual(j.digest(events,2000,'Waiting'),'Waiting')
        opener.assert_not_called()
        send=opener.return_value.open
        send.return_value.__enter__.return_value.status=204
        self.assertEqual(j.digest(events,900,'Waiting'),'Sent')
        self.assertIn(b'1 updates',send.call_args.args[0].data)
        send.side_effect=ValueError('secret')
        self.assertEqual(j.digest(events,900,'Waiting'),'Failed')
