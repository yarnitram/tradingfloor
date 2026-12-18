import json
import sqlite3
import unittest
from unittest.mock import patch
from pathlib import Path
import body_atr
import discord_routes
from engine import Bar,reference_scores,scan
from paper_journal import initialize


class Bodies(unittest.TestCase):
    def setUp(self):
        self.bars=[Bar(i*14400,100,101,99,100) for i in range(15)]

    def test_wick_cannot_trigger(self):
        for close,ratio in [(100,0),(101,0.5),(99,0.5),(104,2),(96,2)]:
            bars=self.bars+[Bar(15*14400,100,130,70,close)]
            score=reference_scores(bars,body=True)[16*14400]
            self.assertEqual(score,ratio)
            self.assertEqual(discord_routes.large(dict(atr=score)),ratio>=2)
            self.assertEqual(reference_scores(bars)[16*14400],30)

    def test_prior_only(self):
        bars=self.bars+[Bar(15*14400,100,104,98,104),Bar(16*14400,100,1000,1,555)]
        self.assertEqual(reference_scores(bars,body=True)[16*14400],2)

    def test_live_scan_rejects_wick_only_and_accepts_one_atr_body(self):
        cfg=dict(profiles=['4h'],hours=24,entry=.382,sl=1.05,tp=-2,min_reference_atr=1)
        start=16*14400
        sweep=Bar(start,100,131,99,101)
        for close,expected in [(101,0),(102,1)]:
            ref=Bar(15*14400,100,130,70,close)
            data={'4h':self.bars+[ref,Bar(start,close,131,99,101)],
                  '15m':[],'5m':[sweep]}
            got=scan(data,'4h',cfg,start+300)
            self.assertEqual(len(got),expected)
            if got:self.assertEqual(got[0]['status'],'Potential')

    @patch('body_atr.load')
    def test_existing_trade(self,load):
        load.return_value={'4h':self.bars+[Bar(15*14400,100,110,90,101)]}
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        key=initialize(db,{},0)[0]
        for symbol,high in [('A_USDT',110),('B_USDT',109)]:
            t=dict(atr=10,range=[90,high],fill=250000,R=-1,status='SL')
            db.execute('INSERT INTO paper VALUES(?,?,?,?,?,?)',
                       (key,symbol,'4h-230400-1','SL',250300,json.dumps(t)))
        self.assertEqual(body_atr.rescore(db,key,Path('.')),(2,1))
        self.assertEqual(body_atr.rescore(db,key,Path('.')),(0,0))
        a,b=[json.loads(row[0]) for row in db.execute('SELECT body FROM paper ORDER BY symbol')]
        self.assertEqual(a['range_atr'],10)
        self.assertEqual(a['atr'],.5)
        self.assertEqual(a['R'],-1)
        self.assertEqual(a['range'],[90,110])
        self.assertIsNone(b['atr'])

    def test_no_legacy_flash(self):
        row=body_atr.restore(json.dumps(dict(atr=5,active=[dict(atr=6)])))
        self.assertIsNone(row['atr'])
        self.assertIsNone(row['active'][0]['atr'])
