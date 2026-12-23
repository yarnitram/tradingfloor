import os
import io
import unittest
from unittest.mock import patch
from PIL import Image
import discord_routes as route
from engine import Bar
from market_alerts import Alerts
from market_charts import render
from lifecycle import line
import paper_journal as journal


class Routing(unittest.TestCase):
    def setUp(self):
        self.env={k:'https://discord.com/api/webhooks/'+str(i)+'/dummy' for i,k in
                  enumerate([route.DEFAULT,route.CRT,route.RESULTS,route.WATCH],1)}
        env=patch.dict(os.environ,self.env)
        env.start()
        self.addCleanup(env.stop)
        self.routes=route.routes('v1')
        self.q=Alerts(lambda *x:None,routes=self.routes)
        self.addCleanup(self.q.db.close)
        self.t=dict(symbol='DEMO_USDT',id='4h-14400-1',side=1,atr=2,ready=28800,
                    updated=28800,status='Ready',expires=115200,levels=dict(entry=10,sl=9,tp=13))
        self.s=dict(id=self.t['id'],side=1,start=14400,close=28800,range=[9,11],
                    status='Ready',events=[['Confirmed',28800],['Ready',28800]])

    def test_cutoffs(self):
        for status in route.WATCH_STAGES:
            self.assertEqual(route.target(dict(self.t,status=status,atr=1)),route.WATCH)
        for status in route.STAGES:
            for value in (.99999999,1.99999999,None,float('nan')):
                expected=None if status in ('Ready','Open') and (value is None or value!=value or value<1) else route.DEFAULT
                self.assertEqual(route.target(dict(self.t,atr=value,status=status)),expected)
            for value in (2,2.0001,5):
                self.assertEqual(route.target(dict(self.t,atr=value,status=status)),route.CRT)
        for status in route.OUTCOMES:
            for value in (None,0.2,2,7):
                self.assertEqual(route.target(dict(self.t,status=status,atr=value)),route.RESULTS)

    def test_dark_system_uses_only_its_own_channels(self):
        env=dict(self.env, **{route.DARK:'https://discord.com/api/webhooks/5/dummy',
                              route.DARK_JOURNAL:'https://discord.com/api/webhooks/6/dummy'})
        with patch.dict(os.environ,env):
            scopes=route.routes('v1')
        event=dict(self.t,strategy='dark_system')
        self.assertEqual(route.scope_for(event,scopes),scopes[route.DARK])
        for status in ('Open','Ready'):
            self.assertEqual(route.scope_for(dict(event,status=status),scopes),scopes[route.DARK])
        for status in ('TP','SL','Expired','Ambiguous','Gap'):
            self.assertEqual(route.scope_for(dict(event,status=status),scopes),scopes[route.DARK_JOURNAL])
        self.assertIsNone(route.scope_for(event,self.routes))

    def test_ltf_dark_system_uses_its_own_channel_for_all_paper_stages(self):
        env=dict(self.env, **{route.LTF_DARK:'https://discord.com/api/webhooks/7/dummy'})
        with patch.dict(os.environ,env):
            scopes=route.routes('ltf-v1')
        event=dict(self.t,strategy='ltf_dark_system',frame='5m')
        for status in ('Ready','Open','TP','SL','Expired','Ambiguous','Gap'):
            item=dict(event,status=status)
            self.assertEqual(route.target(item),route.LTF_DARK)
            self.assertEqual(route.scope_for(item,scopes),scopes[route.LTF_DARK])
            self.assertIsNone(route.scope_for(item,self.routes))
        self.assertIsNone(route.target(dict(event,status='Confirmed')))

    def test_legacy_sub_one_entry_is_suppressed_but_result_is_kept(self):
        low=dict(self.t,atr=.1618)
        for status in ('Ready','Open'):
            self.assertIsNone(route.scope_for(dict(low,status=status),self.routes))
        self.q.submit([low])
        self.assertEqual(self.q.depth(),0)
        bucket=self.routes[route.DEFAULT]
        self.q.db.execute("INSERT INTO delivery VALUES (?,?,?,?,?,?,'Queued',NULL,NULL)",
                          (bucket,low['symbol'],low['id'],'Open',low['updated'],
                           __import__('json').dumps(dict(low,status='Open'))))
        self.assertEqual(self.q.claim(low['updated']+1),[])
        self.assertEqual(self.q.db.execute('SELECT state FROM delivery').fetchone()[0],'Suppressed')
        self.assertEqual(route.target(dict(low,status='SL')),route.RESULTS)

    def test_reference_then_sweep_are_separate_and_fresh(self):
        ref=Bar(0,100,111,89,105)
        five=[Bar(14400,105,112,101,103)]
        signal=dict(id='4h-14400--1',side=-1,start=14400,range=[89,111],
                    events=[['Potential',14700]])
        out=route.watch_events(ref,14400,1.25,[signal],five,14700)
        self.assertEqual([e['status'] for e in out],['Reference','Swept'])
        self.assertEqual([route.scope_for(e,self.routes) for e in out],
                         [self.routes['Reference'],self.routes['Swept']])
        self.assertEqual(out[1]['_sweep'],112)
        self.assertEqual(out[1]['_return'],103)
        self.assertEqual(out[1]['body'],[100,105])
        self.assertEqual(route.watch_events(ref,14400,.99,[signal],five,14700),[])
        self.assertEqual(route.watch_events(ref,14400,1.25,[signal],five,15301),[])
        self.assertEqual(route.watch_events(ref,14400,1.25,[signal],five,14700,15000),[])

    def test_sweep_waits_for_closed_return_into_body(self):
        ref=Bar(0,100,111,89,105)
        signal=dict(id='4h-14400--1',side=-1,start=14400,range=[89,111],
                    events=[['Potential',14700]])
        outside=[Bar(14400,105,112,104,108)]
        self.assertEqual([e['status'] for e in route.watch_events(
            ref,14400,1.2,[signal],outside,14700)],['Reference'])
        edge=Bar(14700,108,110,102,105)
        self.assertNotIn('Swept',[e['status'] for e in route.watch_events(
            ref,14400,1.2,[signal],outside+[edge],15000)])
        returned=Bar(14700,108,110,102,103)
        self.assertNotIn('Swept',[e['status'] for e in route.watch_events(
            ref,14400,1.2,[signal],outside+[returned],14999)])
        events=route.watch_events(ref,14400,1.2,[signal],outside+[returned],15000)
        self.assertEqual(events[-1]['status'],'Swept')
        self.assertEqual(events[-1]['updated'],15000)
        self.assertEqual(events[-1]['_sweep'],112)
        self.assertEqual(events[-1]['_return'],103)
        self.assertEqual(route.watch_events(ref,14400,1.2,[signal],outside+[returned],15601),[])

    @patch('urllib.request.build_opener')
    def test_watch_stages_use_new_destination(self,opener):
        post=opener.return_value.open
        post.return_value.__enter__.return_value.status=200
        post.return_value.__enter__.return_value.read.return_value=b'{"id":"101","guild_id":"22","channel_id":"33"}'
        ref=Bar(0,100,111,89,105)
        signal=dict(id='4h-14400--1',side=-1,start=14400,range=[89,111],
                    events=[['Potential',14700]])
        events=[dict(e,symbol='DEMO_USDT') for e in route.watch_events(
            ref,14400,1.25,[signal],[Bar(14400,105,112,101,103)],14700)]
        self.q.submit(events)
        with patch('market_charts.attachments',return_value=[]):
            for _ in events:
                self.assertEqual(self.q.send(14701),'Sent')
                self.assertEqual(post.call_args.args[0].full_url,self.env[route.WATCH]+'?wait=true')

    def test_confirmation(self):
        self.assertEqual(route.milestones([self.s],{14400:1.999},28800),[])
        self.assertEqual(route.milestones([self.s],{14400:2},29401),[])
        m=route.milestones([self.s],{14400:2},28801)[0]
        self.assertEqual(m['status'],'Confirmed')
        self.assertNotIn('levels',m)
        self.assertFalse(route.milestones([dict(self.s,events=[['Potential',2]])],{14400:2},28800))

    def test_three_candle_confirmation_uses_c3_close(self):
        s=dict(self.s,close=28800,validated=43200,updated=43200,
               events=[['Potential',14700],['Confirmed',43200]])
        self.assertEqual(route.milestones([s],{14400:2},43199),[])
        self.assertEqual(route.milestones([s],{14400:2},43200)[0]['updated'],43200)

    @patch('urllib.request.build_opener')
    def test_lifecycle_delivery(self,opener):
        post=opener.return_value.open
        post.return_value.__enter__.return_value.status=200
        post.return_value.__enter__.return_value.read.return_value=b'{"id":"101","guild_id":"22","channel_id":"33"}'
        db=self.q.db
        cohort=journal.initialize(db,{},0)
        changes=journal.record(db,cohort,self.t['symbol'],[self.t],[Bar(28800,11,11,8,9)],29100)
        self.assertEqual([r['status'] for r in changes],['Ready','Open','SL'])
        pending=route.milestones([self.s],{14400:2},29100)
        batch=list(route.events(db,cohort[0],self.t['symbol'],pending,changes))
        self.q.submit(batch)
        self.assertEqual(self.q.depth(),4)
        with patch('market_charts.attachments',return_value=[]):
            for key in [route.CRT,route.CRT,route.CRT,route.RESULTS]:
                self.assertEqual(self.q.send(29101),'Sent')
                self.assertEqual(post.call_args.args[0].full_url,self.env[key]+'?wait=true')
        self.q.submit(batch)
        self.assertEqual(self.q.depth(),0)
        self.assertEqual(post.call_count,4)

    def test_unfilled_expiry(self):
        s=dict(self.s,status='Expired',expires=115200)
        event=route.milestones([s],{14400:.4},115201)[0]
        self.assertEqual(event['status'],'Expired')
        self.assertNotIn('levels',event)
        self.assertIn('closed',line(dict(event,symbol='DEMO_USDT')))

    def test_confirmed_then_failed_crt_routes_to_results(self):
        s=dict(self.s,status='Failed CRT',updated=29100,events=[['Confirmed',28800],['Failed CRT',29100]])
        event=route.milestones([s],{14400:1.2},29101)[0]
        self.assertEqual(event['status'],'Failed CRT')
        self.assertEqual(route.scope_for(event,self.routes),self.routes[route.RESULTS])
        self.assertIn('rejected',line(dict(event,symbol='DEMO_USDT')))

    @patch('market_charts.load')
    def test_confirmed_panel(self,load):
        for side,expected in [(1,8),(-1,12)]:
            t=dict(self.s,status='Confirmed',side=side,updated=28800,symbol='DEMO_USDT',atr=2)
            load.return_value={'4h':[Bar(0,10,11,9,10),Bar(14400,10,12 if side<0 else 11,8 if side>0 else 9,10),
                                     Bar(28800,10,99,1,10)]}
            png=render(t)
            self.assertEqual(t['_sweep'],expected)
            self.assertIn(str(expected),line(t))
            with Image.open(io.BytesIO(png)) as img:
                self.assertEqual(img.size,(1080,864))

    def test_mixed_queue(self):
        self.q.submit([self.t,dict(self.t,symbol='B',atr=1),dict(self.t,symbol='C',status='TP')])
        self.assertEqual([e['symbol'] for e in self.q.claim(28801)],['DEMO_USDT'])
        self.assertEqual(self.q.depth(),2)
