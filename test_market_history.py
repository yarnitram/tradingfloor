import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from market_history import Bar, merge, load, update, three_minute, TF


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
                self.assertEqual(get.call_count,8)
                self.assertGreater(len(data['3m']),600)
                self.assertIn('1h',data)
                self.assertIn('1d',data)

    def test_optional_1h_failure_keeps_other_frames_scanning(self):
        def fixture(sym,tf,start,now):
            if tf=='1h':
                raise OSError('temporary feed failure')
            s=TF[tf]
            return [Bar(t,2,3,1,2) for t in range(start,now+1,s)]
        with tempfile.TemporaryDirectory() as tmp, patch('market_history.fetch',side_effect=fixture):
            with patch('market_history.time.time',return_value=1800000001):
                data=update(Path(tmp),'BTC_USDT')
        self.assertEqual(data['1h'],[])
        self.assertTrue(data['4h'])

    def test_three_minute_uses_only_complete_one_minute_groups(self):
        def fixture(symbol,frame,start,now):
            self.assertEqual(frame,'1m')
            return [Bar(t,2,3,1,2) for t in range(start,now,60)]
        with patch('market_history.fetch',side_effect=fixture) as fetch:
            bars=three_minute('BTC_USDT',[],3001)
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(bars[0].t,0)
        self.assertEqual(bars[-1].t,2700)
        self.assertTrue(all(b.t%180==0 for b in bars))
