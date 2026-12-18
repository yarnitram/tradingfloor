import gzip
import json
import unittest
from ticker_stream import Tickers


def frame(now, **values):
    return json.dumps(dict(channel='push.tickers',ts=now*1000,
        data=[dict(symbol=k,lastPrice=v) for k,v in values.items()]))


class Stream(unittest.TestCase):
    def test_partial_and_rollover(self):
        s=Tickers()
        s.ingest(gzip.compress(frame(14395,A_USDT=42,B_USDT=90).encode()),14395)
        s.ingest(frame(14397,A_USDT=40),14397)
        s.ingest(frame(14398,A_USDT=45),14398)
        p,info=s.snapshot()
        self.assertEqual(p['A_USDT'],(14398,45,40,45))
        self.assertIn('B_USDT',p)
        s.ingest(frame(14401,A_USDT=43),14401)
        self.assertEqual(s.snapshot()[0]['A_USDT'],(14401,43,43,43))

    def test_invalid(self):
        s=Tickers()
        s.ingest(frame(12,A_USDT='nan',B_USDT=-1),12)
        self.assertFalse(s.snapshot()[0])
        with self.assertRaises(ValueError):
            s.ingest(frame(12,A_USDT=1),500)
