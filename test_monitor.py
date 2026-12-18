import unittest
from unittest.mock import patch
from engine import Bar, scan
from market_history import roll
from market_monitor import analyze, CONFIG, snapshot, aggregate
from feeds import demo


class Monitor(unittest.TestCase):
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
