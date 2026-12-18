import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from market_history import Bar, merge, load, update, TF


class History(unittest.TestCase):
    def test_overlap(self):
        old=[Bar(i*300,2,3,1,2) for i in range(16)]
        last=Bar(4500,2,4,1,3)
        self.assertEqual(merge(old,[last],'5m',4510),old[:-1]+[last])
        with self.assertRaises(ValueError):
            merge(old,[Bar(5100,2,3,1,2)],'5m',5150)

    def test_cache(self):
        def fixture(sym,tf,start,now):
            s=TF[tf]
            return [Bar(t,2,3,1,2) for t in range(start,now+1,s)]
        with tempfile.TemporaryDirectory() as tmp, patch('market_history.fetch',side_effect=fixture) as get:
            root=Path(tmp)
            with patch('market_history.time.time',return_value=1800000001):
                data=update(root,'BTC_USDT')
                self.assertEqual(data,load(root/'BTC_USDT.z'))
                self.assertEqual(data,update(root,'BTC_USDT'))
                self.assertEqual(get.call_count,4)
