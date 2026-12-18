import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import Bar
from feeds import demo
import historical_lab as lab


class Historical(unittest.TestCase):
    def setUp(self):
        data,_=demo()
        self.start=data['4h'][4].t
        self.end=self.start+28800
        bars=data['5m']
        self.five=[Bar(bars[0].t-i*300,105,106,104,105) for i in range(768,0,-1)]+bars
        self.five.extend(Bar(self.five[-1].t+300,105,106,104,105) for _ in range(16))
        self.data={'5m':self.five,'15m':lab.roll(self.five,3),'4h':lab.roll(self.five,48)}

    def test_cutoff(self):
        rows=lab.replay('DEMO_USDT',self.data,self.start,self.end)
        self.assertTrue(rows)
        self.assertTrue(all(t['ready']<self.end and t['updated']<=self.end for t in rows))
        self.assertTrue(all(t['atr'] is not None for t in rows))
        for bars in self.data.values():
            bars.append(Bar(self.end,105,9999,1,2))
        self.assertEqual(rows,lab.replay('DEMO_USDT',self.data,self.start,self.end))

    def test_reject_gaps(self):
        del self.five[-3]
        with self.assertRaises(ValueError):
            lab.replay('DEMO_USDT',self.data,self.start,self.end)
        with self.assertRaises(ValueError):
            lab.roll(self.five,48)

    def test_export_parity(self):
        rows=lab.replay('DEMO_USDT',self.data,self.start,self.end)
        snapshot=dict(rows=rows+rows,start=self.start,end=self.end,used=1,total=1)
        records=list(csv.DictReader(io.StringIO(lab.export(snapshot,{}))))
        counted=[r for r in records if r['counted_custom_close']=='True']
        baseline=lab.report(snapshot,{})['all']
        self.assertGreater(len(counted),0)
        self.assertEqual(len(counted),baseline['closed'])
        self.assertAlmostEqual(sum(float(t['net_R']) for t in counted),baseline['net'],places=5)

    def test_invalid_window(self):
        with self.assertRaises(ValueError):
            lab.read_snapshot(Path('.'),'../settings')
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            (p/'recent.json').write_text(json.dumps({'config':{}}))
            with self.assertRaises(ValueError):
                lab.read_snapshot(p,'recent')

    def test_skipped_markets(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            (p/'universe.json').write_text(json.dumps(dict(symbols=['A_USDT','B_USDT'])))
            with patch('historical_lab.load',side_effect=[{},self.data]),patch('historical_lab.replay',side_effect=[ValueError('gap'),[]]):
                r=lab.recent(p,self.end)
            self.assertEqual((r['used'],r['total']),(1,2))
            self.assertEqual(r['skipped'],{'A_USDT':'gap'})
