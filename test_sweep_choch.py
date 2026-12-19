import sqlite3
import unittest

from engine import Bar
import paper_journal as journal
import sweep_choch as sweep


class SweepChoch(unittest.TestCase):
    def test_examples_use_point_a_and_broken_swing(self):
        short=sweep.plan(.03737,.03153,-1,sweep.Decimal('.00001'))
        self.assertEqual((short['entry'],short['sl']),(.03376,.03738))
        self.assertAlmostEqual((short['entry']-short['tp'])/(short['sl']-short['entry']),2.85,delta=.001)
        long=sweep.plan(.06747,.10794,1,sweep.Decimal('.00001'))
        self.assertEqual((long['entry'],long['sl']),(.09248,.06746))
        self.assertAlmostEqual((long['tp']-long['entry'])/(long['entry']-long['sl']),2.85,delta=.001)

    def fixture(self):
        five=[]
        for hour in range(16):
            for sub in range(12):
                high,low=105,95
                if hour==6 and sub==0: high=120
                if hour==8 and sub==0: low=90
                if hour==14 and sub==0: high=121
                if hour==14 and sub==1: low=89
                five.append(Bar(hour*3600+sub*300,100,high,low,100))
        return five

    def test_swing_is_revealed_only_after_five_right_candles(self):
        five=self.fixture()
        self.assertEqual(sweep.scan_frame(five,'1h',14*3600),[])
        setup=sweep.scan_frame(five,'1h',14*3600+600)
        self.assertEqual(len(setup),1)
        self.assertEqual((setup[0]['side'],setup[0]['signal']['old'],
                          setup[0]['signal']['broken']),(-1,120,90))
        self.assertEqual(setup[0]['ready'],14*3600+600)
        self.assertEqual(sweep.scan_frame(five,'1h',14*3600+300),[])

    def test_paper_cohort_is_separate_from_crt(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        crt=journal.initialize(db,{'engine':'crt'},0)
        other=journal.initialize(db,{'engine':'sweep_choch'},0)
        self.assertNotEqual(crt[0],other[0])
        candidate=sweep.scan_frame(self.fixture(),'1h',14*3600+600)[0]
        journal.record(db,other,'DEMO_USDT',[candidate],[],candidate['ready'])
        self.assertEqual(journal.report(db,other,candidate['ready'])['counts'],{'Ready':1})
        self.assertEqual(journal.report(db,crt,candidate['ready'])['counts'],{})


if __name__=='__main__':
    unittest.main()
