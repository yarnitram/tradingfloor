import unittest, json
from math import exp, log
from unittest.mock import patch
from engine import *
from feeds import demo,mexc,bybit,validate
from app import config,chart
cfg=config()['strategies'][0]
class Tests(unittest.TestCase):
    def setUp(self):
        self.data,self.now=demo()
        self.start=1767225600
    def target(self):
        return next(x for x in scan(self.data,'4h',cfg,self.now) if x['start']==self.start)
    def test_fib(self):
        self.assertAlmostEqual(levels(100,110,cfg)['entry'],exp(log(110)+.382*(log(100)-log(110))))
        self.assertAlmostEqual(levels(110,100,cfg)['entry'],exp(log(100)+.382*(log(110)-log(100))))
        self.assertEqual(levels(100,110,dict(entry=.382,sl=1.05,tp=-2))['entry'],106.18)
    def test_demo(self):
        r=self.target()
        ref=next(b for b in self.data['4h'] if b.t==r['start']-14400)
        self.assertEqual(r['levels']['tp2'],ref.h if r['side']==1 else ref.l)
        self.assertEqual([s for s,t in r['events']],['Potential','Confirmed','Ready','Open','TP'])
        self.assertAlmostEqual(r['R'],abs((r['levels']['tp']-r['levels']['entry'])/(r['levels']['sl']-r['levels']['entry'])))
        self.assertTrue(chart(dict(r,exchange='DEMO',symbol='TEST_USDT',name='CRT v1'),self.data).startswith(b'\x89PNG'))
    def test_ambiguous(self):
        filled=self.target()['fill']
        i=next(i for i,b in enumerate(self.data['5m']) if b.t==filled)
        x=self.data['5m'][i]
        self.data['5m'][i]=x._replace(l=95,h=130)
        self.assertEqual(self.target()['status'],'Ambiguous')
    def test_short(self):
        for key,v in self.data.items():
            self.data[key]=[Bar(b.t,250-b.o,250-b.l,250-b.h,250-b.c) for b in v]
        r=self.target()
        self.assertEqual((r['side'],r['status']),(-1,'TP'))
    def test_potential(self):
        self.now=self.start+11*300
        self.assertEqual(self.target()['status'],'Potential')
    def test_pre_c3_break_waits_for_validation(self):
        e=dict(side=1,time=self.start+40*300,origin=95,wick=105)
        with patch('engine.structure',return_value=([e],[])):
            r=self.target()
            self.assertEqual(r['ready'],r['validated'])
            self.assertEqual(r['signal']['time'],e['time'])
    def test_pre_c3_touched_limit_is_missed(self):
        e=dict(side=1,time=self.start+40*300,origin=101,wick=110)
        with patch('engine.structure',return_value=([e],[])):
            r=self.target()
            self.assertIn(e['time'],r['missed'])
            self.assertNotIn('ready',r)
    def test_break_before_sweep_is_ignored(self):
        e=dict(side=1,time=self.start+5*300,origin=95,wick=105,kind='CHoCH')
        with patch('engine.structure',return_value=([e],[])):
            self.assertNotIn('ready',self.target())
    def test_c3_requires_closed_body_return(self):
        confirmed=self.target()
        self.assertEqual(dict(confirmed['events'])['Confirmed'],confirmed['validated'])
        self.now=confirmed['validated']-1
        self.assertNotIn('Confirmed',dict(self.target()['events']))
        self.now=confirmed['validated']
        c3=next(i for i,b in enumerate(self.data['4h']) if b.t==confirmed['close'])
        b=self.data['4h'][c3]
        self.data['4h'][c3]=b._replace(c=confirmed['range'][1]+1)
        self.assertEqual(self.target()['status'],'Failed CRT')
        self.assertEqual(self.target()['updated'],confirmed['validated'])
        ref=next(x for x in self.data['4h'] if x.t==confirmed['start']-14400)
        self.data['4h'][c3]=b._replace(c=ref.o)
        self.assertEqual(self.target()['status'],'Failed CRT')
        self.data['4h'][c3]=b._replace(h=confirmed['range'][1]+1)
        self.assertEqual(self.target()['status'],'Failed CRT')
    def test_c2_return_requires_c3_to_hold_c2_swept_wick(self):
        original=self.target()
        self.now=original['validated']
        i=next(i for i,b in enumerate(self.data['4h']) if b.t==original['close'])
        c3=self.data['4h'][i]
        c2=next(b for b in self.data['4h'] if b.t==original['start'])
        with patch('engine.structure',return_value=([],[])):
            self.data['4h'][i]=c3._replace(l=c2.l-.1)
            self.assertEqual(self.target()['status'],'Failed CRT')
            self.data['4h'][i]=c3._replace(h=c2.h+.1)
            self.assertEqual(self.target()['status'],'Confirmed')

    def test_c3_can_complete_return_when_c2_did_not(self):
        original=self.target()
        self.now=original['validated']
        i=next(i for i,b in enumerate(self.data['4h']) if b.t==original['start'])
        c2=self.data['4h'][i]
        self.data['4h'][i]=c2._replace(c=original['range'][0]+.1)
        with patch('engine.structure',return_value=([],[])):
            self.assertEqual(self.target()['status'],'Confirmed')
    def test_opposite_c1_extreme_rejects_before_entry(self):
        original=self.target()
        self.assertEqual(original['status'],'TP')
        i=next(i for i,b in enumerate(self.data['5m']) if b.t==original['ready'])
        bar=self.data['5m'][i]
        self.data['5m'][i]=bar._replace(h=original['range'][1]+1)
        result=self.target()
        self.assertEqual(result['status'],'Failed CRT')
        self.assertNotIn('fill',result)
        self.assertEqual(result['updated'],bar.t+300)

    def test_opposite_c1_extreme_rejects_confirmed(self):
        original=self.target()
        i=next(i for i,b in enumerate(self.data['5m']) if b.t==original['close'])
        bar=self.data['5m'][i]
        self.data['5m'][i]=bar._replace(h=original['range'][1]+1)
        with patch('engine.structure',return_value=([],[])):
            result=self.target()
        self.assertEqual(result['status'],'Failed CRT')
        self.assertNotIn('levels',result)
    def test_later_4h_close_beyond_swept_c1_low_rejects_pending_setup(self):
        original=self.target()
        self.now=original['validated']+TF['4h']
        i=next(i for i,b in enumerate(self.data['4h']) if b.t==original['validated'])
        bar=self.data['4h'][i]
        self.data['4h'][i]=bar._replace(l=original['range'][0]-2,c=original['range'][0]+.1)
        self.now-=300
        with patch('engine.structure',return_value=([],[])), patch('engine.opposite_sweep',return_value=False):
            self.assertEqual(self.target()['status'],'Confirmed')
        self.now+=300
        self.data['4h'][i]=bar._replace(l=original['range'][0]-2,c=original['range'][0]-1)
        with patch('engine.structure',return_value=([],[])), patch('engine.opposite_sweep',return_value=False):
            result=self.target()
        self.assertEqual(result['status'],'Failed CRT')
        self.assertEqual(result['updated'],self.now)
        self.assertNotIn('ready',result)
    def test_confirmed_waits_only_one_more_4h_candle_for_break(self):
        original=self.target()
        deadline=original['validated']+TF['4h']
        with patch('engine.structure',return_value=([],[])), patch('engine.opposite_sweep',return_value=False):
            self.now=deadline-300
            waiting=self.target()
            self.assertEqual(waiting['status'],'Confirmed')
            self.assertEqual(waiting['expires'],deadline)
            self.now=deadline
            expired=self.target()
            self.assertEqual(expired['status'],'Expired')
            self.assertEqual(expired['updated'],deadline)
        self.now=deadline
        ready_event=dict(side=1,time=deadline,origin=95,wick=105,kind='MSS')
        with patch('engine.structure',return_value=([ready_event],[])), patch('engine.opposite_sweep',return_value=False):
            ready=self.target()
        self.assertEqual(ready['status'],'Ready')
        self.assertEqual(ready['expires'],original['validated']+cfg['hours']*3600)
    def test_no_future_pivots(self):
        bars=self.data['5m']
        for i in range(20,len(bars),13):
            self.assertEqual(structure(bars[:i],300)[0],[x for x in structure(bars,300)[0] if x['time']<=bars[i-1].t+300])
    def test_bad_feed(self):
        with self.assertRaises(ValueError):validate(self.data['5m'][:-1]+self.data['5m'][-2:-1],'5m',self.now)
    def test_adapters(self):
        with patch('feeds.get',return_value={'success':True,'data':dict(time=[60],open=[2],high=[4],low=[1],close=[3])}):
            self.assertEqual(mexc('BTC_USDT','5m',600),[Bar(60,2,4,1,3)])
        with patch('feeds.get',return_value={'retCode':0,'result':{'list':[['60000','2','4','1','3']]}}):
            self.assertEqual(bybit('BTC_USDT','5m',600),[Bar(60,2,4,1,3)])
if __name__=='__main__':unittest.main()

