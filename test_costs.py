import unittest
from costs import enrich
from copy import deepcopy
class PaperCosts(unittest.TestCase):
    def setUp(self):
        self.a=dict(fee_bps=2,slippage_bps=1,funding_bps_8h=1)
        self.r=dict(id='MEXC-BTC_USDT-abc-4h-1-1',exchange='MEXC',symbol='BTC_USDT',frame='4h',side=1,fill=300,events=[['Open',300]],updated=29100,status='TP',R=2,levels=dict(entry=100,sl=90,tp=120))
    def test_long(self):
        enrich([self.r],self.a)
        self.assertAlmostEqual(self.r['netR'],2-.0044-.0022-.001)
    def test_short_stop(self):
        self.r.update(side=-1,status='SL',R=-1,levels=dict(entry=100,sl=110,tp=80))
        enrich([self.r],self.a)
        self.assertAlmostEqual(self.r['netR'],-1-.0063+.001)
    def test_ambiguous(self):
        self.r.update(status='Ambiguous')
        enrich([self.r],self.a)
        self.assertNotIn('netR',self.r)
    def test_overlap(self):
        b=deepcopy(self.r)
        b['id']+='-different-crt'
        c=deepcopy(b)
        c['events'][0][1]+=300
        enrich([self.r,b,c],self.a)
        self.assertEqual(self.r['execution'],b['execution'])
        self.assertNotEqual(b['execution'],c['execution'])
    def test_zero(self):
        enrich([self.r],dict.fromkeys(self.a,0))
        self.assertEqual(self.r['netR'],2)
    def test_invalid(self):
        with self.assertRaises(ValueError): enrich([self.r],dict(self.a,fee_bps=-1))

