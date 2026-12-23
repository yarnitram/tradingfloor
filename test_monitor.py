import unittest
from unittest.mock import patch
import json
import sqlite3
import threading
import tempfile
from pathlib import Path
import urllib.request
from http.server import ThreadingHTTPServer
from engine import Bar, scan
from market_history import roll
from market_monitor import analyze, CONFIG, snapshot, aggregate, sweep_frame_report, View, examine
from feeds import demo


class Monitor(unittest.TestCase):
    def test_daily_dashboard_serves_separate_view(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),View)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{server.server_address[1]}/daily') as response:
                html=response.read().decode()
            self.assertIn('1D CRT',html)
            self.assertIn('15M CHoCH',html)
            self.assertIn('data-tf="1d"',html)
            self.assertIn('id="labPanel" hidden',html)
            self.assertIn('window.CRT_MODE="1d"',html)
            self.assertNotIn('data-tf="5m"',html)
        finally:
            server.shutdown();server.server_close()

    def test_daily_scan_is_separate_from_existing_market_scan(self):
        base=dict(asof=123,active=[],_milestones=[])
        with patch('market_monitor.update',return_value={}), patch('market_monitor.analyze',
             return_value=(base,[],[])), patch('market_monitor.daily_crt.analyze',
             return_value=(dict(active=[dict(status='Confirmed')]),[],[])):
            row,_,_=examine('DEMO_USDT')
        self.assertEqual(row['daily']['active'][0]['status'],'Confirmed')
        with patch('market_monitor.update',return_value={}), patch('market_monitor.analyze',
             return_value=(dict(base),[],[])), patch('market_monitor.daily_crt.analyze',
             side_effect=ValueError('missing daily candles')):
            row,_,_=examine('DEMO_USDT')
        self.assertNotIn('error',row)
        self.assertIn('missing daily candles',row['daily']['error'])

    def test_dark_search_reaches_older_journal_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            db=sqlite3.connect(root/'signals.db')
            db.execute('CREATE TABLE paper(k TEXT,symbol TEXT,setup TEXT,status TEXT,cursor INTEGER,body TEXT)')
            for i in range(60):
                frame='4h' if i==0 else '1h'
                trade=dict(symbol='DEMO_USDT' if i==0 else 'OTHER_USDT',
                           frame=frame,status='Ready',updated=i)
                db.execute('INSERT INTO paper VALUES (?,?,?,?,?,?)',
                           ('dark','DEMO_USDT' if i==0 else 'OTHER_USDT',str(i),'Ready',i,json.dumps(trade)))
            db.commit();db.close()
            server=ThreadingHTTPServer(('127.0.0.1',0),View)
            server.sweep_cohort='dark'
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with patch('market_monitor.STATE',root):
                    base=f'http://127.0.0.1:{server.server_address[1]}'
                    with urllib.request.urlopen(base+'/sweep/trades.json?frame=4h&q=DEMO') as response:
                        page=json.load(response)
                self.assertEqual(page['count'],1)
                self.assertEqual(page['rows'][0]['symbol'],'DEMO_USDT')
            finally:
                server.shutdown();server.server_close()

    def test_sweep_frame_totals_are_separate_from_crt(self):
        import paper_journal as journal
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        crt=journal.initialize(db,{'engine':'crt'},0)
        sweep=journal.initialize(db,{'engine':'sweep_choch'},0)
        trade=dict(id='paper-1',side=1,frame='2h',ready=300,expires=7200,
                   levels=dict(entry=10,sl=9,tp=12.85))
        journal.record(db,sweep,'DEMO_USDT',[trade],[],300)
        self.assertEqual(sweep_frame_report(db,sweep[0])[1]['Ready'],1)
        self.assertEqual(sweep_frame_report(db,crt[0])[1]['Ready'],0)

    def test_separate_sweep_page_and_data_route(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),View)
        self.addCleanup(server.server_close)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        base=f'http://127.0.0.1:{server.server_address[1]}'
        with patch('market_monitor.HEALTH',{'sweep_journal':{'counts':{'Ready':2}},
                                            'sweep_frames':[{'frame':'1h','Ready':2}],
                                            'sweep_matches':{'1h':3,'2h':1,'4h':0},
                                            'sweep_scanned':641,
                                            'done':642,'completed':100,'failures':1}):
            with urllib.request.urlopen(base+'/sweep') as response:
                self.assertIn(b'Dark System',response.read())
            with urllib.request.urlopen(base+'/sweep.js') as response:
                script=response.read()
                self.assertIn(b"darkPage=window.DARK_LTF?'ltf':'sweep'",script)
                self.assertIn(b"fetch('/'+darkPage+'.json'",script)
            with urllib.request.urlopen(base+'/sweep.json') as response:
                page=json.load(response)
            self.assertEqual(page['journal']['counts'],{'Ready':2})
            self.assertEqual(page['frames'][0]['frame'],'1h')
            self.assertEqual(page['matches']['4h'],0)
            self.assertEqual(page['scan_pairs'],641)
            self.assertFalse(page['discord'])
            self.assertNotIn('rows',page)

    def test_rollover(self):
        big=[Bar(i*900,2,3,1,2) for i in range(16)]
        small=[Bar(t,2,4,1,3) for t in range(13500,14701,300)]
        result=roll(big,small,'15m',14710)
        self.assertEqual(result[-2],Bar(13500,2,4,1,3))
        self.assertEqual(result[-1],Bar(14400,2,4,1,3))
        self.assertIsNone(roll(big,small[1:],'15m',14710))

    def test_parity(self):
        data,now=demo()
        first=data['4h'][0].t
        data['4h']=[Bar(first-i*14400,105,106,104,105) for i in range(25,0,-1)]+data['4h']
        expected=scan(data,'4h',CONFIG,now)
        actual=analyze(data,now)
        self.assertEqual([(x['id'],x['status']) for x in actual['active']],
            sorted([(x['id'],x['status']) for x in expected if x['status'] in ('Ready','Open','Confirmed')],
                key=lambda x:('Ready','Open','Confirmed').index(x[1])))
        self.assertGreater(actual['atr'],0)

    def test_two_sided(self):
        with patch('market_monitor.BOOK',{'X_USDT':dict(period=0,lo=10,hi=20,low=9,high=15)}), patch('market_monitor.TICKERS.snapshot',return_value=({'X_USDT':(500,14,13,21)},{})):
            self.assertEqual(snapshot(510)['rows'][0]['sweep'],'Two-sided')
            self.assertNotIn('sweep',snapshot(14401)['rows'][0])

    def test_daily_range_uses_daily_tick_and_keeps_book_unchanged(self):
        row=dict(asof=100,period=0,lo=10,hi=20,low=10,high=15,
                 daily=dict(period=0,lo=8,hi=22,low=9,high=21,active=[]))
        with patch('market_monitor.BOOK',{'X_USDT':row}), patch(
                'market_monitor.TICKERS.snapshot',return_value=({'X_USDT':(500,14,7,23)},{})):
            self.assertEqual(snapshot(510)['rows'][0]['daily']['sweep'],'Two-sided')
        self.assertNotIn('sweep',row['daily'])
