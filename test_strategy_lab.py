import json
import sqlite3
import unittest

import paper_journal as journal
import strategy_lab as lab
from profitability import performance


class Lab(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.key=journal.initialize(self.db,{},0)[0]
        self.base=dict(id='1',symbol='A',side=1,status='TP',fill=300,updated=600,
                       ready=300,levels=dict(entry=10,sl=9,tp=12),R=2,atr=1.5,
                       bias={'4h':'Bullish','15m':'Neutral'},zones={'FVG':[9,10]})

    def save(self,t):
        self.db.execute('INSERT INTO paper VALUES(?,?,?,?,?,?)',
                        (self.key,t['symbol'],t['id'],t['status'],900,json.dumps(t)))

    def custom(self,**query):
        return lab.compare(self.db,self.key,{k:[v] for k,v in query.items()})['rules'][0]

    def test_missing_versus_absent(self):
        self.save(self.base)
        self.save(dict(self.base,symbol='B',zones=None))
        self.save(dict(self.base,symbol='C',zones={}))
        x=self.custom(zone='FVG')
        self.assertEqual(x['missing'],1)
        self.assertEqual(x['baseline']['closed'],2)
        self.assertEqual(x['selected']['closed'],1)
        self.assertIsNone(self.custom(zone='iFVG')['selected']['rate'])

    def test_threshold(self):
        self.assertTrue(lab.match(self.base,1.5,'4h','FVG'))
        self.assertFalse(lab.match(self.base,1.50001,'4h','FVG'))
        self.assertIsNone(lab.match(dict(self.base,atr=None),1,'any','any'))
        self.assertTrue(lab.match(dict(self.base,atr=None),0,'any','any'))

    def test_bias(self):
        self.assertFalse(lab.match(self.base,0,'both','any'))
        short=dict(self.base,side=-1,bias={'4h':'Bearish','15m':'Bearish'},zones={'iFVG':[9,10]})
        self.assertTrue(lab.match(short,1,'both','either'))
        self.assertFalse(lab.match(short,1,'both','FVG'))
        self.assertIsNone(lab.match(dict(short,bias={}),2,'4h','any'))

    def test_dedupe_after_filter(self):
        self.save(self.base)
        self.save(dict(self.base,id='2',atr=2.5))
        x=self.custom(atr='2')
        self.assertEqual(x['baseline']['setups'],2)
        self.assertEqual(x['selected']['setups'],1)
        self.assertEqual(x['baseline']['closed'],1)
        self.assertEqual(x['baseline']['net'],x['selected']['net'])

    def test_unresolved_and_isolation(self):
        self.save(dict(self.base,status='Open'))
        self.db.execute("UPDATE paper SET k='other'")
        self.save(dict(self.base,status='Ambiguous'))
        self.save(dict(self.base,id='2',status='Ready'))
        x=self.custom()
        self.assertEqual(x['selected']['setups'],2)
        self.assertIsNone(x['selected']['net'])
        self.assertIsNone(x['selected']['drawdown'])

    def test_baseline_parity_readonly(self):
        rows=[self.base,dict(self.base,symbol='B',status='SL',R=-1,updated=900)]
        for t in rows:
            self.save(t)
        self.db.execute('PRAGMA query_only=1')
        r=lab.compare(self.db,self.key,{})
        self.assertEqual(len(r['rules']),9)
        self.assertEqual(r['all'],r['rules'][0]['selected'])
        self.assertEqual(r['all']['rate'],50)
        expected=performance(rows)['fills']
        for key in ('net','average','drawdown'):
            self.assertEqual(r['all'][key],expected[key])

    def test_invalid_parameters(self):
        for query in ({'atr':['NaN']},{'atr':['-1']},{'atr':['1','2']},{'atr':['inf']},
                      {'bias':['5m']},{'zone':['bad']},{'order':['buy']}):
            with self.assertRaises(ValueError):
                lab.compare(self.db,self.key,query)
