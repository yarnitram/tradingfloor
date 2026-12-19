import sqlite3
import unittest

from engine import Bar, TF
import paper_journal as journal
import sweep_choch as sweep
from sweep_audit import replay_symbol


class SweepChoch(unittest.TestCase):
    def test_examples_use_point_a_and_broken_swing(self):
        short=sweep.plan(.03737,.03153,-1,sweep.Decimal('.00001'))
        self.assertEqual((short['entry'],short['sl']),(.03376,.03738))
        self.assertAlmostEqual((short['entry']-short['tp'])/(short['sl']-short['entry']),2.85,delta=.001)
        long=sweep.plan(.06747,.10794,1,sweep.Decimal('.00001'))
        self.assertEqual((long['entry'],long['sl']),(.09248,.06746))
        self.assertAlmostEqual((long['tp']-long['entry'])/(long['entry']-long['sl']),2.85,delta=.001)

    def fixture(self,frame='1h'):
        five=[]
        count=TF[frame]//300
        for hour in range(16):
            for sub in range(count):
                high,low=105,95
                if hour==6 and sub==0: high=120
                if hour==8 and sub==0: low=90
                if hour==14 and sub==0: high=121
                if hour==14 and sub==1: low=89
                five.append(Bar(hour*TF[frame]+sub*300,100,high,low,100))
        return five

    def test_all_three_timeframes_find_the_same_pattern(self):
        for frame in sweep.FRAMES:
            with self.subTest(frame=frame):
                five=self.fixture(frame)
                ready=14*TF[frame]+600
                setups=sweep.scan_frame(five,frame,ready)
                self.assertEqual(len(setups),1)
                self.assertEqual((setups[0]['frame'],setups[0]['ready']),(frame,ready))

    def test_older_4h_swings_remain_visible_with_native_history(self):
        five=self.fixture('4h')
        ready=14*TF['4h']+600
        truncated=[b for b in five if b.t>=13*TF['4h']]
        self.assertEqual(sweep.scan_frame(truncated,'4h',ready),[])
        higher=sweep.closed_higher(five,'4h')
        candidate=sweep.scan_frame(truncated,'4h',ready,higher)[0]
        self.assertEqual(candidate['signal']['old'],120)
        self.assertEqual(candidate['signal']['point_a_time'],14*TF['4h'])

    def test_2h_search_uses_extended_1h_cache(self):
        five=self.fixture('2h')
        ready=14*TF['2h']+600
        truncated=[b for b in five if b.t>=13*TF['2h']]
        self.assertEqual(sweep.scan_frame(truncated,'2h',ready),[])
        one=sweep.closed_higher(five,'1h')
        matches=sweep.scan(truncated,ready,{'1h':one})
        self.assertTrue(any(row['frame']=='2h' for row in matches))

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

    def test_future_price_precision_does_not_change_a_ready_setup(self):
        five=self.fixture()
        ready=14*3600+600
        original=sweep.scan_frame(five,'1h',ready)[0]['levels']
        later=five+[Bar(16*3600,100,105.00001,95,100)]
        self.assertEqual(sweep.scan_frame(later,'1h',16*3600+300)[0]['levels'],original)

    def test_read_only_replay_follows_the_paper_fill_rule(self):
        five=self.fixture()
        before=list(five)
        rows=replay_symbol('DEMO_USDT',five)
        self.assertEqual([(t['frame'],t['status']) for t in rows],[('1h','Open')])
        self.assertEqual(five,before)


if __name__=='__main__':
    unittest.main()
