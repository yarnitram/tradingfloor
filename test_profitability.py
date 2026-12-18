import json
import sqlite3
import unittest
from copy import deepcopy

import lifecycle
import market_alerts
import paper_journal as journal
from profitability import performance, ASSUMPTIONS

ZERO=dict.fromkeys(ASSUMPTIONS,0)


def trade(stamp, outcome='TP', symbol='A'):
    return dict(symbol=symbol,id=str(stamp),side=1,fill=stamp-28800,ready=stamp-29100,
                updated=stamp,status=outcome,R=2 if outcome=='TP' else -1,
                levels=dict(entry=100,sl=90,tp=120))


class Profitability(unittest.TestCase):
    def test_costs_and_no_mutation(self):
        t=trade(30000)
        before=deepcopy(t)
        r=performance([t],dict(fee_bps=2,slippage_bps=1,funding_bps_8h=1))['fills']
        self.assertEqual(r['net'],1.9924)
        self.assertEqual(r['drawdown'],0)
        self.assertEqual(r['positive'],1)
        self.assertEqual(t,before)

    def test_short_funding_credit_and_first_loss(self):
        t=dict(trade(30000,'SL'),side=-1,levels=dict(entry=100,sl=110,tp=80))
        r=performance([t],dict(fee_bps=2,slippage_bps=1,funding_bps_8h=1))['setups']
        self.assertEqual(r['fundingR'],-0.001)
        self.assertEqual(r['drawdown'],1.0053)
        self.assertEqual(r['net'],-1.0053)

    def test_simultaneous_closes_and_recovery(self):
        rows=[trade(30000),trade(30300,'SL'),trade(30300,'TP','B'),
              trade(30600,'SL'),trade(30900,'SL'),trade(31200)]
        r=performance(reversed(rows),ZERO)['fills']
        self.assertEqual(r['drawdown'],2)
        self.assertEqual(r['net'],3)
        self.assertEqual(r['curve'],[[30000,2],[30300,3],[30600,2],[30900,1],[31200,3]])

    def test_distinct(self):
        a=trade(30000)
        rows=[a,dict(a,id='other'),dict(a,symbol='B'),dict(a,fill=900)]
        r=performance(rows,ZERO)
        self.assertEqual(r['fills']['count'],3)
        self.assertEqual(r['setups']['count'],4)
        self.assertEqual(r['fills']['net'],6)

    def test_no_results(self):
        rows=[dict(status=s) for s in ('Gap','Ambiguous','Expired','Open','Ready')]
        r=performance(rows)['fills']
        self.assertIsNone(r['net'])
        self.assertIsNone(r['drawdown'])

    def test_chart_limit(self):
        r=performance([trade(30000+i*300,'SL') for i in range(140)],ZERO)['fills']
        self.assertEqual(len(r['curve']),120)
        self.assertEqual(r['curve'][-1][1],-140)
        self.assertEqual(r['drawdown'],140)

    def test_group_and_timeline(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        cohort=journal.initialize(db,{},0)
        market_alerts.initialize(db,'test')
        t=trade(30000)
        db.execute('INSERT INTO paper VALUES(?,?,?,?,?,?)',(cohort[0],'A',t['id'],'TP',30000,json.dumps(t)))
        r=journal.report(db,cohort,31000)
        v=r['profit']['setups']['net']
        for group in r['groups'].values():
            self.assertAlmostEqual(group[0]['net'],v,places=5)
        item=lifecycle.timeline(db,cohort[0],'test')['items'][0]
        self.assertAlmostEqual(item['costs']['netR'],v,places=5)
        self.assertEqual(db.execute('SELECT body FROM paper').fetchone()[0],json.dumps(t))
