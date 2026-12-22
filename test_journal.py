import sqlite3
import unittest
from unittest.mock import patch
import paper_journal as j
from engine import Bar


class Journal(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.c = j.initialize(self.db, {}, 100)
        self.t = dict(id='x', side=1, ready=300, expires=1200, levels=dict(entry=10, sl=9, tp=13))
        self.fill = Bar(300,11,11,10,10)
        self.win = Bar(600,10,13,10,12)

    def run_scan(self, bars, now=900, symbol='A'):
        return j.record(self.db,self.c,symbol,[self.t],bars,now)

    def stats(self):
        return j.report(self.db,self.c,1000)

    def test_restart_and_rollout(self):
        self.run_scan([self.fill])
        self.assertEqual(j.initialize(self.db,{},900),self.c)
        j.record(self.db,self.c,'A',[],[self.win],900)
        self.assertFalse(self.run_scan([self.fill,self.win]))
        self.assertEqual(self.stats()['gross'],3)
        self.assertEqual(self.stats()['rate'],100)
        self.assertFalse(j.report(self.db,j.initialize(self.db,{'v':2},950),1000)['counts'])

    def test_ambiguity_and_denominator(self):
        self.run_scan([self.fill,self.win])
        self.run_scan([Bar(300,10,11,8,9)],symbol='B')
        self.run_scan([Bar(300,11,13,10,10)],symbol='C')
        self.run_scan([self.fill,Bar(600,10,14,8,11)],symbol='D')
        self.assertEqual(self.stats()['counts'],dict(TP=1,SL=1,Ambiguous=2))
        self.assertEqual(self.stats()['rate'],50)
        self.assertEqual(self.stats()['gross'],2)

    def test_gap_baseline_and_partial(self):
        self.run_scan([self.win])
        self.run_scan([self.fill],450,'B')
        self.t['ready']=0
        self.run_scan([self.fill],600,'C')
        self.assertEqual(self.stats()['counts'],dict(Gap=1,Ready=1))
        self.assertIsNone(self.stats()['rate'])

    def test_breakdowns(self):
        self.t['atr']=1.5
        self.run_scan([self.fill,self.win])
        self.t['atr']=1
        self.run_scan([Bar(300,10,11,8,9)],symbol='B')
        del self.t['atr']
        self.run_scan([self.fill],symbol='C')
        self.t.update(ready=28800,expires=30000,side=-1,atr=2)
        self.run_scan([],now=28800,symbol='D')
        self.t.update(ready=57600,expires=60000,atr=.99)
        self.run_scan([],now=57600,symbol='E')
        groups=self.stats()['groups']
        for rows in groups.values():
            self.assertEqual(sum(r['total'] for r in rows),5)
            self.assertEqual(sum(r['closed'] for r in rows),2)
            self.assertEqual(sum(r['gross'] for r in rows),2)
        self.assertEqual(len(groups['atr']),5)
        self.assertEqual(len(groups['session']),3)
        self.assertEqual(groups['direction'][0]['average'],1)
        self.assertEqual(groups['direction'][0]['rate'],50)
        self.assertIsNone(groups['direction'][1]['rate'])

    def test_full_cohort_not_recent_only(self):
        for i in range(51):
            self.run_scan([self.fill,self.win],symbol=str(i))
        stats=self.stats()
        self.assertEqual(len(stats['recent']),50)
        self.assertEqual(len(stats['groups']['pair']),51)
        self.assertEqual(stats['groups']['direction'][0]['closed'],51)

    def test_expiry(self):
        self.t['expires']=600
        self.run_scan([Bar(300,11,12,11,11),self.win])
        self.assertEqual(self.stats()['counts'],dict(Expired=1))

    def test_ready_rejected_on_opposite_c1_sweep(self):
        self.t['range']=[8,12]
        events=self.run_scan([Bar(300,11,13,10,11)])
        self.assertEqual([e['status'] for e in events],['Ready','Failed CRT'])
        self.assertEqual(self.stats()['counts'],{'Failed CRT':1})
        self.assertNotIn('fill',self.stats()['recent'][0])

    def test_existing_ready_is_reconciled_after_rule_change(self):
        self.t['range']=[8,12]
        trade=dict(self.t,status='Ready',cursor=900)
        j.advance(trade,[Bar(300,11,13,10,11),Bar(600,11,11,10,11)],900)
        self.assertEqual((trade['status'],trade['updated']),('Failed CRT',600))

    def test_filled_trade_keeps_normal_sl_tp_rules(self):
        self.t['range']=[8,12]
        events=self.run_scan([self.fill,Bar(600,10,13,10,12)])
        self.assertEqual(events[-1]['status'],'TP')

    def test_short(self):
        self.t.update(side=-1,levels=dict(entry=10,sl=11,tp=7))
        self.run_scan([Bar(300,9,10,9,10),Bar(600,10,10,7,8)])
        self.assertEqual(self.stats()['counts'],dict(TP=1))

    def test_tp2_touch_does_not_close_trade_before_tp1(self):
        trade=dict(self.t,status='Open',fill=300,cursor=600,
                   levels=dict(entry=10,sl=9,tp=13,tp2=11))
        j.advance(trade,[Bar(600,10,11,9.5,10.8)],900)
        self.assertEqual(trade['status'],'Open')
        self.assertEqual(trade['first_target'],'TP2')
        self.assertEqual(trade['tp2_hit'],900)
        j.advance(trade,[Bar(900,11,13,10.5,12)],1200)
        self.assertEqual(trade['status'],'TP')
        self.assertEqual(trade['R'],3)
        self.assertEqual(trade['first_target'],'TP2')

    def test_tp1_first_is_terminal(self):
        trade=dict(self.t,status='Open',fill=300,cursor=600,
                   levels=dict(entry=10,sl=9,tp=13,tp2=14))
        j.advance(trade,[Bar(600,10,13,9.5,12)],900)
        self.assertEqual(trade['status'],'TP')
        self.assertEqual(trade['first_target'],'TP1')
        self.assertNotIn('tp2_hit',trade)

    def test_same_candle_tp2_and_stop_has_unknown_order(self):
        trade=dict(self.t,status='Open',fill=300,cursor=600,
                   levels=dict(entry=10,sl=9,tp=13,tp2=11))
        j.advance(trade,[Bar(600,10,11,9,10)],900)
        self.assertEqual(trade['status'],'SL')
        self.assertEqual(trade['first_target'],'Same candle; order unknown')
        self.assertNotIn('tp2_hit',trade)

    def test_tp2_milestone_emits_once_and_keeps_open(self):
        self.t['levels']['tp2']=11
        self.run_scan([self.fill],now=600)
        events=self.run_scan([Bar(600,10,11,9.5,10.8)],now=900)
        self.assertEqual([e['status'] for e in events],['TP2 hit'])
        self.assertEqual(self.stats()['counts'],{'Open':1})
        self.assertEqual(self.run_scan([Bar(600,10,11,9.5,10.8)],now=900),[])

    @patch.dict('os.environ',{'TFMARKET_DISCORD_WEBHOOK':''})
    @patch('urllib.request.build_opener')
    def test_digest(self, opener):
        events=self.run_scan([self.fill,self.win])
        self.assertEqual(j.digest(events,900,'Waiting'),'Off')
        j.os.environ['TFMARKET_DISCORD_WEBHOOK']='https://discord.com/api/webhooks/123/dummy'
        self.assertEqual(j.digest(events,2000,'Waiting'),'Waiting')
        opener.assert_not_called()
        send=opener.return_value.open
        send.return_value.__enter__.return_value.status=204
        self.assertEqual(j.digest(events,900,'Waiting'),'Sent')
        self.assertEqual(send.call_args.args[0].data.count(b'4H CRT'),1)
        send.side_effect=ValueError('secret')
        self.assertEqual(j.digest(events,900,'Waiting'),'Failed')
