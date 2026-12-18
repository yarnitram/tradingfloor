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
            self.assertEqual(image.size,(1280,810))
            self.assertEqual(image.format,'PNG')
            image.verify()
        self.assertLess(len(png),900000)

    def test_legacy_and_cutoff(self):
        event = dict(self.event,status='Open')
        for key in ('bias','signal','zones','atr'):
            del event[key]
        with patch.object(charts,'load',return_value=self.data), patch('chart.chart') as draw:
            charts.render(event)
        row, data = draw.call_args.args
        self.assertEqual(data['4h'][-1].t+14400,row['close'])
        self.assertEqual(data['5m'][-1].t+300,self.now)
        self.assertLessEqual(data['15m'][-1].t+900,self.now)

    def test_bad_cache(self):
        with patch.object(charts,'load',return_value={}):
            self.assertEqual(charts.attachments([self.event]),[])
        with self.assertRaises(ValueError):
            charts.render(dict(self.event,symbol='../DEMO_USDT'))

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
