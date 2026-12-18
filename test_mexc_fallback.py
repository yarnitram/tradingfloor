import io,unittest,ssl,urllib.error
from unittest.mock import patch
from feeds import mexc_live
def response(start=300):
    return dict(success=True,data=dict(time=list(range(start,start+4500,300)),open=[2]*15,low=[1]*15,high=[4]*15,close=[3]*15))
class Fallback(unittest.TestCase):
    def fetch(self):return mexc_live('BTC_USDT','5m',4510)
    def test_recovery(self):
        with patch('feeds.get',side_effect=[TimeoutError(),response(),response()]) as get:
            self.assertEqual(self.fetch(),self.fetch())
            self.assertEqual([x.args[0].split('/')[2] for x in get.call_args_list],['api.mexc.com','api.mexc.co','api.mexc.com'])
            self.assertEqual(get.call_args_list[0].args[0].split('/',3)[3],get.call_args_list[1].args[0].split('/',3)[3])
    def test_bad_primary(self):
        for failed in [response(-600),{'success':True,'data':{}},urllib.error.HTTPError('url',503,'down',{},io.BytesIO()),urllib.error.URLError('dns')]:
            with patch('feeds.get',side_effect=[failed,response()]) as get:
                self.assertEqual(len(self.fetch()),15)
                self.assertEqual(get.call_count,2)
    def test_both_down(self):
        with patch('feeds.get',side_effect=[TimeoutError(),response(-900)]) as get:
            with self.assertRaisesRegex(ValueError,'both feeds failed'):self.fetch()
            self.assertEqual(get.call_count,2)
    def test_no_retry(self):
        for failed in [urllib.error.HTTPError('url',code,'denied',{},io.BytesIO()) for code in (401,403,429,451)]+[urllib.error.URLError(ssl.SSLCertVerificationError()),dict(success=False)]:
            with patch('feeds.get',side_effect=[failed,response()]) as get:
                with self.assertRaises((RuntimeError,OSError)):self.fetch()
                self.assertEqual(get.call_count,1)
if __name__=='__main__':unittest.main()
