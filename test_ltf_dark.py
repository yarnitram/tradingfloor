import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from engine import Bar, TF
import ltf_dark
import paper_journal
from market_monitor import View
from test_sweep_choch import SweepChoch


def body_fixture(frame):
    bars=SweepChoch().fixture(frame)
    step=TF[frame]
    bars[16]=Bar(16*step,100,120,95,120)
    bars[26]=Bar(26*step,100,121,95,121)
    bars[27]=Bar(27*step,100,105,89,89)
    return bars


class LtfDark(unittest.TestCase):
    def test_5m_and_15m_use_closed_body_breaks(self):
        for frame in ('3m','5m','15m'):
            with self.subTest(frame=frame):
                step=TF[frame]
                bars=body_fixture(frame)
                data={frame:bars}
                signals=ltf_dark.scan(data,28*step)
                rows=[s for s in signals if s['frame']==frame]
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['signal']['break_type'],'body-close')
                bars[27]=Bar(27*step,100,105,89,100)
                self.assertFalse([s for s in ltf_dark.scan(data,28*step) if s['frame']==frame])

    def test_30m_is_built_from_complete_15m_pairs(self):
        bars=body_fixture('30m')
        fifteen=[]
        for bar in bars:
            fifteen.extend((Bar(bar.t,bar.o,bar.h,bar.l,bar.o),
                            Bar(bar.t+900,bar.o,bar.h,bar.l,bar.c)))
        data={'15m':fifteen}
        candles=ltf_dark.sources(data,28*1800)
        self.assertEqual(candles['30m'][26],bars[26])
        rows=[s for s in ltf_dark.scan(data,28*1800,candles) if s['frame']=='30m']
        self.assertEqual(len(rows),1)
        fifteen.pop(28*2+1)
        self.assertNotIn(28*1800,[b.t for b in ltf_dark.sources(data,30*1800)['30m']])

    def test_three_minute_activation_keeps_old_frames_and_rejects_backfill(self):
        self.assertEqual(ltf_dark.JOURNAL_FRAMES,('5m','15m','30m'))
        rows=[dict(frame='3m',ready=100),dict(frame='3m',ready=200),
              dict(frame='5m',ready=100)]
        self.assertEqual(ltf_dark.forward(rows,200),rows[1:])

    def test_ltf_page_and_journal_are_separate(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        htf=paper_journal.initialize(db,{'engine':'bos_choch'},0)
        ltf=paper_journal.initialize(db,{'engine':'ltf_bos_choch'},0)
        candidate=ltf_dark.scan({'5m':body_fixture('5m')},28*300)[0]
        paper_journal.record(db,ltf,'DEMO_USDT',[candidate],ltf_dark.sources(
            {'5m':body_fixture('5m')},28*300),28*300)
        self.assertEqual(paper_journal.report(db,ltf,28*300)['counts'],{'Ready':1})
        self.assertEqual(paper_journal.report(db,htf,28*300)['counts'],{})
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            disk=sqlite3.connect(root/'signals.db')
            disk.execute('CREATE TABLE paper(k TEXT,symbol TEXT,setup TEXT,status TEXT,cursor INTEGER,body TEXT)')
            trade=dict(symbol='DEMO_USDT',frame='5m',status='Ready',updated=28*300)
            disk.execute('INSERT INTO paper VALUES (?,?,?,?,?,?)',
                         ('ltf','DEMO_USDT','one','Ready',28*300,json.dumps(trade)))
            disk.commit();disk.close()
            server=ThreadingHTTPServer(('127.0.0.1',0),View)
            server.ltf_cohort='ltf'
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                base=f'http://127.0.0.1:{server.server_address[1]}'
                with patch('market_monitor.STATE',root):
                    with urllib.request.urlopen(base+'/ltf') as response:
                        html=response.read().decode()
                    with urllib.request.urlopen(base+'/ltf/trades.json?frame=5m') as response:
                        page=json.load(response)
                self.assertIn('LTF Dark System',html)
                self.assertIn('window.DARK_LTF=true',html)
                self.assertIn('3m candles combine complete 1m',html)
                self.assertEqual(page['count'],1)
                self.assertEqual(page['rows'][0]['frame'],'5m')
            finally:
                server.shutdown();server.server_close()


if __name__=='__main__':
    unittest.main()
