import unittest
from math import exp, log
from unittest.mock import patch

from engine import Bar, TF, reference_scores, scan


class DailyCRT(unittest.TestCase):
    def setUp(self):
        day=TF['1d']
        self.cfg=dict(profiles=['1d'],hours=48,entry=.382,sl=1.05,tp=-2,
                      min_reference_atr=1,log_fib=True,tp2_boundary=True)
        self.c1=20*day
        self.c2=21*day
        self.c3=22*day
        self.validated=23*day
        daily=[Bar(i*day,100,103,97,102) for i in range(20)]
        daily.extend([Bar(self.c1,100,110,90,106),
                      Bar(self.c2,106,112,95,103),
                      Bar(self.c3,103,105,97,102)])
        small=[Bar(self.c2+i*900,103,105,95,103) for i in range(192)]
        small[0]=Bar(self.c2,106,112,100,103)
        small.append(Bar(self.validated,102,102,99,100))
        hourly=[Bar(self.c2+i*3600,103,105,95,103) for i in range(48)]
        self.data={'1d':daily,'1h':hourly,'15m':small}

    def result(self, now, changes=None):
        if changes is None:
            changes=[]
        with patch('engine.structure',return_value=(changes,[])):
            return next(s for s in scan(self.data,'1d',self.cfg,now) if s['start']==self.c2)

    def test_requires_closed_c3_and_body_atr(self):
        ratio=reference_scores(self.data['1d'],body=True,frame='1d')[self.c2]
        self.assertGreaterEqual(ratio,1)
        self.assertEqual(self.result(self.validated-1)['status'],'Potential')
        confirmed=self.result(self.validated)
        self.assertEqual(confirmed['status'],'Confirmed')
        self.assertEqual(confirmed['updated'],self.validated)
        self.data['1d'][-1]=self.data['1d'][-1]._replace(c=106)
        self.assertEqual(self.result(self.validated)['status'],'Failed CRT')

    def test_c2_return_requires_c3_to_hold_swept_high(self):
        c3=self.data['1d'][-1]
        self.data['1d'][-1]=c3._replace(h=113)
        self.assertEqual(self.result(self.validated)['status'],'Failed CRT')
        self.data['1d'][-1]=c3._replace(l=94)
        self.assertEqual(self.result(self.validated)['status'],'Confirmed')

    def test_c3_can_complete_return_when_c2_did_not(self):
        c2=self.data['1d'][-2]
        self.data['1d'][-2]=c2._replace(c=108)
        self.assertEqual(self.result(self.validated)['status'],'Confirmed')

    def test_choch_and_mss_use_log_fib_without_requiring_1h_zone(self):
        event=dict(time=self.validated+900,side=-1,origin=110,wick=100,
                   broken=101,kind='CHoCH')
        result=self.result(self.validated+900,[event])
        self.assertEqual(result['status'],'Ready')
        self.assertAlmostEqual(result['levels']['entry'],exp(log(100)+.382*(log(110)-log(100))))
        self.assertEqual(result['levels']['tp2'],90)
        self.assertEqual(result['zones'],{})
        self.assertEqual(result['small'],'15m')
        self.assertEqual(result['mid'],'1h')
        self.assertEqual(self.result(self.validated+900,[dict(event,kind='MSS')])['status'],'Ready')
        self.data['1h'][-3]=self.data['1h'][-3]._replace(h=103,l=100)
        self.data['1h'][-1]=self.data['1h'][-1]._replace(h=99,l=97)
        with_zone=self.result(self.validated+900,[event])
        self.assertEqual(with_zone['status'],'Ready')
        self.assertIn('FVG',with_zone['zones'])

    def test_daily_ready_uses_external_15m_break(self):
        self.cfg['external_structure']=True
        event=dict(time=self.validated+900,side=-1,origin=110,wick=100,
                   broken=101,kind='MSS',structure='external')
        with patch('engine.external_structure',return_value=[event]):
            result=self.result(self.validated+900)
        self.assertEqual(result['status'],'Ready')
        self.assertEqual(result['signal'],event)

    def test_break_after_sweep_waits_for_c3_then_becomes_ready(self):
        event=dict(time=self.c2+1800,side=-1,origin=120,wick=110,
                   broken=101,kind='MSS')
        self.assertNotIn('ready',self.result(self.validated-1,[event]))
        ready=self.result(self.validated,[event])
        self.assertEqual(ready['status'],'Ready')
        self.assertEqual(ready['ready'],self.validated)
        self.assertTrue(ready['early'])
        self.assertEqual(ready['signal']['time'],event['time'])

    def test_later_daily_close_beyond_swept_c1_high_rejects_pending_setup(self):
        day=TF['1d']
        self.data['1d'].append(Bar(self.validated,102,113,100,111))
        result=self.result(self.validated+day)
        self.assertEqual(result['status'],'Failed CRT')
        self.assertEqual(result['updated'],self.validated+day)
        self.assertNotIn('ready',result)

    def test_early_limit_touch_is_missed(self):
        event=dict(time=self.c2+1800,side=-1,origin=110,wick=100,
                   broken=101,kind='CHoCH')
        result=self.result(self.validated,[event])
        self.assertEqual(result['status'],'Confirmed')
        self.assertIn(event['time'],result['missed'])

    def test_daily_card_shows_three_closed_daily_candles(self):
        import io
        from PIL import Image
        from unittest.mock import patch
        from market_charts import render
        event=dict(symbol='DEMO_USDT',id=f'1d-{self.c2}--1',frame='1d',side=-1,
                   status='Confirmed',updated=self.validated,range=[90,110],atr=1.2)
        with patch('market_charts.load',return_value={k:list(v) for k,v in self.data.items()}):
            png=render(event)
        with Image.open(io.BytesIO(png)) as image:
            self.assertEqual(image.size,(1080,864))
            image.verify()

        trigger=dict(time=self.validated+900,side=-1,origin=110,wick=100,
                     broken=101,kind='CHoCH')
        ready=dict(self.result(self.validated+900,[trigger]),symbol='DEMO_USDT',
                   frame='1d',atr=1.2)
        with patch('market_charts.load',return_value={k:list(v) for k,v in self.data.items()}):
            card=render(ready)
        with Image.open(io.BytesIO(card)) as image:
            self.assertEqual(image.size,(1080,1740))
            image.verify()

    def test_daily_paper_cohort_is_separate_from_four_hour(self):
        import sqlite3
        from contextlib import closing
        import daily_crt
        import paper_journal as journal
        event=dict(time=self.validated+900,side=-1,origin=110,wick=100,
                   broken=101,kind='CHoCH')
        with patch('engine.external_structure',return_value=[event]):
            _,candidates,_=daily_crt.analyze(self.data,self.validated+900)
        self.assertEqual(len(candidates),1)
        with closing(sqlite3.connect(':memory:')) as db:
            daily=journal.initialize(db,daily_crt.CONFIG,0,frame='1d')
            four=journal.initialize(db,dict(profiles=['4h']),0)
            bars=[Bar(self.validated+900+i*300,100,101,99,100) for i in range(3)]
            journal.record(db,daily,'DEMO_USDT',candidates,bars,self.validated+1800)
            self.assertEqual(journal.report(db,daily,self.validated+1800)['counts'],{'Ready':1})
            self.assertEqual(journal.report(db,four,self.validated+1800)['counts'],{})


if __name__=='__main__':
    unittest.main()
