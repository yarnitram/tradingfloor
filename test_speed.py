import ssl
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

import market_history as history
from market_alerts import Alerts
from market_monitor import scan_order
from engine import Bar, structure


class Speed(unittest.TestCase):
    def test_priority(self):
        book={'waiting':dict(asof=910), 'old':dict(asof=10),
              'active':dict(asof=950,active=[dict(status='Open')])}
        self.assertEqual(scan_order(book,book,1000),['old','active','waiting'])

    def test_strict_equal_pivots(self):
        bars=[Bar(t,5,10,1,5) for t in range(0,9000,300)]
        self.assertEqual(structure(bars,300),([],[]))

    @patch('market_history.http.client.HTTPSConnection')
    def test_reuse_and_discard(self, connect):
        with patch.object(history._connections,'pool',{},create=True):
            host=history.MEXC_HOSTS[0]
            url='https://'+host+'/api/v1/contract/kline/BTC_USDT'
            response=connect.return_value.getresponse.return_value.__enter__.return_value
            response.status=200
            response.read.return_value=b'{}'
            history.get(url)
            history.get(url)
            connect.assert_called_once_with(host,timeout=12,context=history._tls)
            self.assertTrue(history._tls.check_hostname)
            self.assertEqual(history._tls.verify_mode,ssl.CERT_REQUIRED)
            response.status=429
            with self.assertRaises(urllib.error.HTTPError):
                history.get(url)
            self.assertFalse(history._connections.pool)
            connect.return_value.close.assert_called_once()

    @patch('market_history.pacer')
    @patch('market_history.get')
    def test_no_denial_fallback(self,get,pacer):
        for code in (403,429):
            get.side_effect=urllib.error.HTTPError('https://example.invalid',code,'blocked',{},None)
            with self.assertRaises(urllib.error.HTTPError):
                history.fetch('BTC_USDT','5m',0,300)
        self.assertEqual(get.call_count,2)
        pacer.throttle.assert_called_once()

    @patch('market_alerts.journal.digest',return_value='Sent')
    def test_alert_batches(self, digest):
        publish=MagicMock()
        q=Alerts(publish)
        self.addCleanup(q.db.close)
        events=[dict(symbol='X',id=i,updated=1000,status='Ready',atr=1) for i in range(12)]
        q.submit(events+[dict(events[0],status='Open'),dict(events[0],id=20,updated=1)])
        digest.assert_not_called()
        q.send(1001)
        self.assertEqual(len(digest.call_args.args[0]),8)
        self.assertEqual(digest.call_args.args[0][0]['status'],'Open')
        q.send(1002)
        self.assertEqual(len(digest.call_args.args[0]),4)
        publish.assert_called_with('Sent',0,1)
        self.assertFalse(q.wake.is_set())

    @patch('market_alerts.journal.digest',side_effect=['Rate limited','Sent'])
    def test_backpressure(self, digest):
        q=Alerts(MagicMock(),limit=1)
        self.addCleanup(q.db.close)
        q.submit([dict(symbol='X',id=i,updated=100,status='Ready',atr=1) for i in (1,2)])
        self.assertEqual(q.dropped,1)
        q.send(110)
        self.assertTrue(q.wake.is_set())
        q.submit([dict(symbol='X',id=2,updated=140,status='Open',atr=1)])
        q.send(175)
        self.assertEqual(digest.call_args.args[0][0]['status'],'Open')
        self.assertFalse(q.pending)
