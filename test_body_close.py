import unittest
from engine import Bar, scan
from feeds import demo

class BodyClose(unittest.TestCase):
    def test_sweep_close_must_be_strictly_inside_reference_body(self):
        data, now = demo()
        first = data['4h'][0]
        data['4h'] = [Bar(first.t-i*14400,105,106,104,105) for i in range(25,0,-1)] + data['4h']
        cfg = dict(profiles=['4h'],hours=24,entry=.382,sl=1.05,tp=-2)
        candidates = [r for r in scan(data,'4h',cfg,now) if r['status'] not in ('Potential','Failed CRT','Two-sided')]
        self.assertTrue(candidates)
        for row in candidates:
            ref = next(x for x in data['4h'] if x.t == row['start']-14400)
            sweep = next(x for x in data['4h'] if x.t == row['start'])
            self.assertLess(min(ref.o,ref.c), sweep.c)
            self.assertLess(sweep.c, max(ref.o,ref.c))
