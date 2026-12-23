import json
import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image

import dark_chart
import lifecycle
from engine import Bar
from io import BytesIO
from unittest.mock import patch
import paper_journal


class DarkChart(unittest.TestCase):
    def test_partial_candle_uses_only_contiguous_closed_5m_bars(self):
        bars=[Bar(14400,10,12,9,11),Bar(14700,11,13,10,12),
              Bar(15000,12,30,1,20)]
        self.assertEqual(dark_chart.partial_bar({'5m':bars},'4h',15000),
                         Bar(14400,10,13,9,12))
        self.assertIsNone(dark_chart.partial_bar({'5m':bars[1:]},'4h',15000))
        self.assertIsNone(dark_chart.partial_bar({'5m':bars},'4h',14400))

    def test_card_uses_closed_timeframe_candles_and_levels(self):
        event=dict(symbol='DEMO_USDT',frame='1h',side=1,status='Ready',
                   start=3600,ready=7200,updated=7200,
                   levels=dict(entry=10.4,sl=9.4,tp=13.25),
                   signal=dict(point_a=9.5,old=9.8,broken=11.0))
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            bars=[Bar(0,10,11,9,10.5),Bar(3600,10.5,11.2,9.5,10.9),
                  Bar(7200,10.9,20,9,15)]
            (root/'DEMO_USDT.z').write_bytes(zlib.compress(
                json.dumps({'1h':bars}).encode()))
            self.assertEqual([b.t for b in dark_chart.frame_bars({'1h':bars},'1h',7200)],[0,3600])
            png=dark_chart.render(event,root)
            image=Image.open(BytesIO(png))
            self.assertEqual(image.size,(1080,850))
            low,high=9,13.25
            pad=(high-low)*.08
            def y(value):
                return round(566-(value-low+pad)/(high-low+2*pad)*(566-203))
            self.assertEqual(image.getpixel((650,y(11.825))),(18,59,59))
            self.assertEqual(image.getpixel((650,y(9.9))),(72,38,48))
            self.assertNotEqual(image.getpixel((580,y(11.825))),(18,59,59))
        event.update(strategy='dark_system')
        message=lifecycle.line(event)
        for detail in ('Dark System','Point A','BOS/IDM','CHoCH','Entry','SL','TP','R:R'):
            self.assertIn(detail,message)

    @patch('urllib.request.build_opener')
    def test_discord_delivery_attaches_dark_card(self,opener):
        event=dict(symbol='DEMO_USDT',id='sweep-1h-0-1',frame='1h',side=1,
                   strategy='dark_system',status='Ready',start=3600,ready=7200,
                   updated=7200,levels=dict(entry=10.4,sl=9.4,tp=13.25),
                   signal=dict(point_a=9.5,old=9.8,broken=11.0))
        post=opener.return_value.open
        post.return_value.__enter__.return_value.status=200
        with patch.dict('os.environ',{'TFMARKET_DARK_WEBHOOK':'https://discord.com/api/webhooks/1/dummy'}), \
             patch('dark_chart.attachments',return_value=[('dark.png',b'PNG')]):
            self.assertEqual(paper_journal.digest([event],7201,'Waiting',
                destination='TFMARKET_DARK_WEBHOOK'),'Sent')
        request=post.call_args.args[0]
        self.assertIn('multipart/form-data',request.headers['Content-type'])
        self.assertIn(b'dark.png',request.data)
