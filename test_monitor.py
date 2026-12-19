import unittest
from unittest.mock import patch
import json
import sqlite3
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from engine import Bar, scan
from market_history import roll
from market_monitor import analyze, CONFIG, snapshot, aggregate, sweep_frame_report, View
from feeds import demo


class Monitor(unittest.TestCase):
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
                                            'done':642,'completed':100,'failures':1}):
            with urllib.request.urlopen(base+'/sweep') as response:
                self.assertIn(b'Dark System',response.read())
            with urllib.request.urlopen(base+'/sweep.js') as response:
                self.assertIn(b'/sweep.json',response.read())
            with urllib.request.urlopen(base+'/sweep.json') as response:
                page=json.load(response)
            self.assertEqual(page['journal']['counts'],{'Ready':2})
            self.assertEqual(page['frames'][0]['frame'],'1h')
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
