import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zlib
import market_monitor as market


class ChartAccess(unittest.TestCase):
    def test_only_known_contracts(self):
        with patch.object(market,'BOOK',{'BTC_USDT':{}}), patch.object(market,'load') as read:
            for path in ['/bars/../4h','/bars/BTC_USDT/2h','/bars/UNKNOWN_USDT/5m',
                         '/signals.db','/bars/BTC_USDT/4h?file=x','/bars/BTC_USDT/../../x']:
                self.assertIsNone(market.chart_data(path))
            read.assert_not_called()

    def test_chart_history(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(market,'CACHE',Path(temp)), patch.object(market,'BOOK',{'BTC_USDT':{}}):
            self.assertIsNone(market.chart_data('/bars/BTC_USDT/4h'))
            data={tf:[[i*sec,10,12,9,11] for i in range(901)] for tf,sec in
                  [('1d',86400),('4h',14400),('1h',3600),('15m',900),('5m',300)]}
            (Path(temp)/'BTC_USDT.z').write_bytes(zlib.compress(json.dumps(data).encode()))
            for tf in data:
                chart=market.chart_data('/bars/BTC_USDT/'+tf)
                self.assertEqual(len(chart['bars']),900)
                self.assertEqual(chart['bars'][0].t,chart['seconds'])
                self.assertEqual(chart['symbol'],'BTC_USDT')
