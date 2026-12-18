import unittest

from engine import Bar, line_confluence


class LineConfluence(unittest.TestCase):
    def test_close_line_swings_and_future_bars(self):
        closes=[100]*22
        closes[5]=90
        closes[10]=110
        closes[15]=95
        bars=[Bar(i*14400,c,120,80,c) for i,c in enumerate(closes)]
        snap=22*14400
        found=line_confluence(bars,snap,100,1)
        self.assertEqual(found['support']['price'],95)
        self.assertEqual(found['resistance']['price'],110)
        self.assertEqual(found['trendline']['anchors'],[[5*14400,90],[15*14400,95]])
        self.assertTrue(found['trendline']['aligned'])
        self.assertEqual(found,line_confluence(bars+[Bar(snap,500,500,500,500)],snap,100,1))

    def test_not_enough_closed_bars(self):
        bars=[Bar(i*14400,100,101,99,100) for i in range(15)]
        self.assertEqual(line_confluence(bars,15*14400,100,-1),
                         {'support':None,'resistance':None,'trendline':None})
