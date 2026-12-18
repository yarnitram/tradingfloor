import unittest
from engine import Bar,reference_scores,atr_limit,scan
from feeds import demo
class RangeTests(unittest.TestCase):
    def test_boundary(self):
        b=[Bar(i*14400,100,101,99,100) for i in range(15)]
        self.assertFalse(reference_scores(b))
        b.append(Bar(15*14400,100,102,99,101))
        self.assertEqual(reference_scores(b),{16*14400:1.5})
        b.append(Bar(16*14400,100,155,50,110))
        self.assertEqual(reference_scores(b)[16*14400],1.5)
    def test_gap(self):
        b=[Bar(i*14400,100,101,99,100) for i in range(18) if i!=12]
        self.assertFalse(reference_scores(b))
    def test_invalid(self):
        for v in [-1,None,'1',True,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):atr_limit(dict(min_reference_atr=v,profiles=['4h']))
        with self.assertRaises(ValueError):atr_limit(dict(min_reference_atr=1,profiles=['1h']))
    def test_preserve(self):
        data,now=demo()
        first=data['4h'][0]
        data['4h']=[Bar(first.t-i*14400,105,106,104,105) for i in range(25,0,-1)]+data['4h']
        cfg=dict(profiles=['4h'],hours=24,entry=.382,sl=1.05,tp=-2)
        base=scan(data,'4h',cfg,now)
        scores=reference_scores(data['4h'],body=True)
        threshold=scores[1767225600]
        self.assertEqual(base,[r for r in scan(data,'4h',dict(cfg,min_reference_atr=0),now)
                               if scores.get(r['start'],0)>=1])
        for k in [0,1,1.25,1.5,2,threshold,threshold+1e-6]:
            got=scan(data,'4h',dict(cfg,min_reference_atr=k),now)
            self.assertEqual(got,[r for r in base if scores.get(r['start'],0)>=max(1,k)])
if __name__=='__main__':unittest.main()
