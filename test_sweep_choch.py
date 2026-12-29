import sqlite3
import unittest

from engine import Bar, TF
import paper_journal as journal
import sweep_choch as sweep


class SweepChoch(unittest.TestCase):
    def test_pivot_waits_for_three_right_candles(self):
        step=TF['1h']
        bars=[Bar(i*step,100,120 if i==3 else 105,95,100) for i in range(7)]
        self.assertEqual(sweep.swings(bars[:6],step),[])
        self.assertIn((7*step,-1,3*step,120),sweep.swings(bars,step))

    def fixture(self, frame='1h', *, same_candle=False):
        step=TF[frame]
        bars=[]
        for i in range(30):
            high,low=105,95
            if i==6: high=110       # Previous high
            if i==9: low=80         # Previous low
            if i==16: high=120      # Higher high: BOS/IDM
            if i==19: low=90        # Higher low: CHoCH
            if i==26: high=121      # Break the high on this timeframe
            if i==27 or (same_candle and i==26): low=89
            bars.append(Bar(i*step,100,high,low,100))
        return bars

    def test_uptrend_to_downtrend_uses_only_closed_setup_timeframe_candles(self):
        for frame in sweep.FRAMES:
            with self.subTest(frame=frame):
                bars=self.fixture(frame)
                step=TF[frame]
                self.assertEqual(sweep.scan_frame([],frame,27*step,bars),[])
                rows=sweep.scan_frame([],frame,28*step,bars)
                self.assertEqual(len(rows),1)
                trade=rows[0]
                self.assertEqual((trade['side'],trade['ready'],trade['step']),(-1,28*step,step))
                self.assertEqual((trade['signal']['old'],trade['signal']['broken'],
                                  trade['signal']['point_a']),(121,90,121))
                self.assertEqual(trade['signal']['idm'],120)
                self.assertEqual([p['label'] for p in trade['signal']['structure_path']][-2:],
                                 ['HL','HH'])
                self.assertEqual(trade['levels']['entry'],102.0)
                self.assertGreater(trade['levels']['sl'],121)
                self.assertLess(trade['levels']['tp'],trade['levels']['entry'])

    def test_downtrend_to_uptrend_is_reverse(self):
        step=TF['1h']
        bars=[]
        for i in range(30):
            high,low=105,95
            if i==6: low=90
            if i==9: high=120
            if i==16: low=80
            if i==19: high=110
            if i==26: low=79
            if i==27: high=111
            bars.append(Bar(i*step,100,high,low,100))
        rows=sweep.scan_frame([], '1h',28*step,bars)
        self.assertEqual(len(rows),1)
        trade=rows[0]
        self.assertEqual((trade['side'],trade['signal']['old'],
                          trade['signal']['broken'],trade['signal']['point_a']),
                         (1,79,110,79))
        self.assertEqual(trade['signal']['idm'],80)
        self.assertLess(trade['levels']['sl'],79)
        self.assertGreater(trade['levels']['tp'],trade['levels']['entry'])

    def test_same_candle_bos_and_choch_is_rejected(self):
        bars=self.fixture(same_candle=True)
        self.assertEqual(sweep.scan_frame([], '1h',28*3600,bars),[])

    def test_body_close_mode_rejects_wicks_at_bos_and_choch(self):
        bars=self.fixture()
        self.assertEqual(sweep.scan_frame([], '1h',28*3600,bars,break_mode='body-close'),[])
        bars[16]=Bar(16*3600,100,120,95,120)
        bars[26]=Bar(26*3600,100,121,95,121)
        self.assertEqual(sweep.scan_frame([], '1h',28*3600,bars,break_mode='body-close'),[])
        bars[27]=Bar(27*3600,100,105,89,89)
        rows=sweep.scan_frame([], '1h',28*3600,bars,break_mode='body-close')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['signal']['break_type'],'body-close')

    def test_choch_uses_protected_external_low_not_later_internal_low(self):
        step=TF['1h']
        bars=[]
        for i in range(50):
            high,low=105,95
            if i==6: high=110
            if i==9: low=80
            if i==18: high=120
            if i==25: low=90       # Protected external HL
            if i==37: low=94       # Smaller internal swing
            if i==45: high=121
            if i==46: low=93       # Internal low swept; external HL holds
            bars.append(Bar(i*step,100,high,low,100))
        self.assertEqual(sweep.scan_frame([], '1h',47*step,bars),[])
        bars[46]=Bar(46*step,100,105,89,100)
        rows=sweep.scan_frame([], '1h',47*step,bars)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['signal']['broken'],90)
        self.assertEqual(rows[0]['signal']['broken_time'],25*step)
        self.assertEqual(rows[0]['signal']['structure_rule'],'external-range-v1')
        self.assertEqual(rows[0]['signal']['idm'],120)
        self.assertNotIn(37*step,[p['time'] for p in rows[0]['signal']['structure_path']])

    def test_choch_uses_protected_external_high_for_long(self):
        step=TF['1h']
        bars=[]
        for i in range(50):
            high,low=105,95
            if i==6: low=90
            if i==9: high=120
            if i==18: low=80
            if i==25: high=110      # Protected external LH
            if i==37: high=106      # Smaller internal swing
            if i==45: low=79
            if i==46: high=107      # Internal high swept; external LH holds
            bars.append(Bar(i*step,100,high,low,100))
        self.assertEqual(sweep.scan_frame([], '1h',47*step,bars),[])
        bars[46]=Bar(46*step,100,111,95,100)
        rows=sweep.scan_frame([], '1h',47*step,bars)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['signal']['broken'],110)
        self.assertEqual(rows[0]['signal']['broken_time'],25*step)

    def test_flat_structure_is_not_called_an_uptrend_reversal(self):
        bars=self.fixture()
        bars[9]=Bar(9*3600,100,105,92,100)  # Latest low 90 is lower, not HL.
        self.assertEqual(sweep.scan_frame([], '1h',28*3600,bars),[])

    def test_2h_uses_complete_aligned_1h_pairs(self):
        bars=self.fixture('2h')
        one=[]
        for b in bars:
            one.extend((Bar(b.t,b.o,b.h,b.l,b.c),
                        Bar(b.t+3600,b.o,b.h,b.l,b.c)))
        data=sweep.sources([],28*7200,{'1h':one})
        self.assertEqual(data['2h'][26],bars[26])
        self.assertEqual(len(sweep.scan_frame([], '2h',28*7200,data['2h'])),1)

    def test_paper_fill_waits_for_next_timeframe_candle(self):
        bars=self.fixture()
        candidate=sweep.scan_frame([], '1h',28*3600,bars)[0]
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        cohort=journal.initialize(db,{'engine':'bos_choch','version':2},0)
        journal.record(db,cohort,'DEMO_USDT',[candidate],{'1h':bars},28*3600)
        self.assertEqual(journal.report(db,cohort,28*3600)['counts'],{'Ready':1})
        entry=candidate['levels']['entry']
        next_bar=Bar(28*3600,entry+1,entry+2,entry-.1,entry+.5)
        journal.record(db,cohort,'DEMO_USDT',[],{'1h':bars+[next_bar]},28*3600+300)
        self.assertEqual(journal.report(db,cohort,28*3600+300)['counts'],{'Ready':1})
        journal.record(db,cohort,'DEMO_USDT',[],{'1h':bars+[next_bar]},29*3600)
        self.assertEqual(journal.report(db,cohort,29*3600)['counts'],{'Open':1})


if __name__=='__main__':
    unittest.main()
