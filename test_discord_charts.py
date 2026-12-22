import io
import os
import unittest
import urllib.error
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

from PIL import Image
from engine import scan
from feeds import demo
from market_monitor import CONFIG
import market_charts as charts
from paper_journal import digest


class Attachments(unittest.TestCase):
    def setUp(self):
        self.data, now = demo()
        event = next(t for t in scan(self.data,'4h',CONFIG,now) if 'levels' in t)
        self.event = dict(event,symbol='DEMO_USDT',atr=1.5)
        self.now = event['updated']

    def test_render(self):
        with patch.object(charts,'load',return_value=self.data):
            png = charts.render(self.event)
        with Image.open(io.BytesIO(png)) as image:
            self.assertEqual(image.size,(1080,1740))
            self.assertEqual(image.format,'PNG')
            image.verify()
        with Image.open(io.BytesIO(png)) as image:
            self.assertEqual(image.getpixel((3,100)),(82,223,186))
            self.assertEqual(image.getpixel((694,411)),(128,186,255))
        self.assertLess(len(png),900000)

    def test_legacy_and_cutoff(self):
        event = dict(self.event,status='Open')
        for key in ('bias','signal','zones','atr'):
            del event[key]
        with patch.object(charts,'load',return_value=self.data), patch('signal_card.chart') as draw:
            charts.render(event)
        row, data = draw.call_args.args
        self.assertEqual(row['_partial_4h'],row['close']+14400)
        self.assertEqual(data['4h'][-1].t,row['_partial_4h'])
        live=[b for b in data['5m'] if row['_partial_4h']<=b.t<self.now]
        self.assertEqual(data['4h'][-1].c,live[-1].c)
        self.assertEqual(data['4h'][-1].h,max(b.h for b in live))
        self.assertEqual(data['5m'][-1].t+300,self.now)
        self.assertLessEqual(data['15m'][-1].t+900,self.now)

    def test_bad_cache(self):
        with patch.object(charts,'load',return_value={}):
            self.assertEqual(charts.attachments([self.event]),[])
        with self.assertRaises(ValueError):
            charts.render(dict(self.event,symbol='../DEMO_USDT'))

    def test_swept_card_uses_only_closed_five_minute_bars(self):
        from engine import Bar
        event=dict(symbol='DEMO_USDT',id='4h-14400--1',side=-1,status='Swept',
                   updated=15000,range=[89,111],body=[100,105],atr=1.2,_return=103)
        data={'4h':[Bar(0,100,111,89,105)],
              '5m':[Bar(14400,105,112,104,108),Bar(14700,108,110,102,103)]}
        with patch.object(charts,'load',return_value=data):
            png=charts.render(event)
        with Image.open(io.BytesIO(png)) as image:
            self.assertEqual(image.size,(1080,864))
            image.verify()
        self.assertEqual(event['_sweep'],112)
        with patch.object(charts,'load',return_value=data):
            files=charts.attachments([event])
        self.assertEqual(len(files),1)
        self.assertTrue(files[0][1].startswith(b'\x89PNG'))

    def test_confirmed_card_contains_closed_c3(self):
        event=dict(symbol='DEMO_USDT',id=self.event['id'],side=self.event['side'],
                   status='Confirmed',updated=self.event['validated'],
                   range=self.event['range'],atr=2)
        with patch.object(charts,'load',return_value=self.data), patch('signal_card.chart') as draw:
            charts.render(event)
        _,frames=draw.call_args.args
        self.assertEqual(frames['4h'][-1].t,self.event['close'])
        self.assertEqual(frames['4h'][-1].t+14400,event['updated'])

    def test_multiple(self):
        body, mime = charts.multipart(b'{}',[('first.png',b'one'),('second.png',b'two')])
        msg = BytesParser(policy=policy.default).parsebytes(('Content-Type: '+mime+'\r\n\r\n').encode()+body)
        parts = list(msg.iter_parts())
        self.assertEqual([p.get_param('name',header='content-disposition') for p in parts],
                         ['payload_json','files[0]','files[1]'])
        self.assertEqual(parts[2].get_filename(),'second.png')
        self.assertEqual(parts[2].get_payload(decode=True),b'two')

    @patch.dict(os.environ,{'TFMARKET_DISCORD_WEBHOOK':'https://discord.com/api/webhooks/123/dummy'})
    @patch('urllib.request.build_opener')
    def test_discord(self, opener):
        send = opener.return_value.open
        ok = send.return_value
        ok.__enter__.return_value.status = 204
        with patch.object(charts,'load',return_value=self.data):
            self.assertEqual(digest([self.event],self.now,'Waiting'),'Sent')
        req = send.call_args.args[0]
        self.assertIn(b'\x89PNG',req.data)
        self.assertIn(b'allowed_mentions',req.data)
        with patch.object(charts,'render',return_value=b'image'):
            send.side_effect=[urllib.error.HTTPError('mock',413,'large',{},None),ok]
            self.assertEqual(digest([self.event],self.now,'Waiting'),'Sent')
            self.assertEqual(send.call_args.args[0].get_header('Content-type'),'application/json')
            send.side_effect=urllib.error.HTTPError('mock',429,'slow',{},None)
            self.assertEqual(digest([self.event],self.now,'Waiting'),'Rate limited')
            self.assertEqual(send.call_count,4)

    def test_signal_details(self):
        import lifecycle
        from engine import Bar
        t=dict(self.event,side=1,bias={'4h':'Bearish','15m':'Bullish','5m':'Neutral'},
               levels=dict(entry=10,sl=9,tp=13),signal=dict(origin=8,wick=12,broken=11,kind='MSS'))
        self.assertEqual(lifecycle.reward(t),'1 : 3.00')
        self.assertAlmostEqual(lifecycle.retrace(t),12*(8/12)**.618)
        bars=[Bar(i*300,10,11,9,10) for i in range(201)]
        self.assertNotIn('EMA200',charts.context(t,bars[:199]))
        self.assertIn('at 5m EMA200',charts.context(t,bars))
        message=lifecycle.line(t)
        self.assertIn('1/3 aligned',message)
        self.assertIn('Against the 4H',message)
        self.assertIn('MSS above',message)
        self.assertNotIn('A+',message)
        self.assertNotIn('0.618',lifecycle.line(dict(t,signal={})))

    def test_long_and_short_cards(self):
        for direction in (-1,1):
            event=dict(self.event,side=direction,levels=dict(entry=105,sl=105-direction,tp=105+3*direction))
            with patch.object(charts,'load',return_value=self.data.copy()):
                image=Image.open(io.BytesIO(charts.render(event)))
                self.assertEqual(image.size,(1080,1740))
                self.assertEqual(image.getpixel((1,1)),(82,223,186))

    def test_batch_budget(self):
        from market_alerts import Alerts
        from lifecycle import line
        q=Alerts(lambda *args:None)
        self.addCleanup(q.db.close)
        q.submit([dict(self.event,symbol='TEST'+str(i)+'_USDT') for i in range(8)])
        batch=q.claim(self.now)
        self.assertTrue(0<len(batch)<8)
        self.assertEqual(len(batch)+q.depth(),8)
        content='\n\n'.join(line(dict(t,_context='x'*120)) for t in batch)
        self.assertLess(len(content.encode('utf-16-le'))//2+60,2000)
