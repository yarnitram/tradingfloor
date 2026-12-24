import unittest
from unittest.mock import patch

from engine import Bar, external_structure, scan
from feeds import demo
from app import config


class ExternalStructure(unittest.TestCase):
    def bars(self, mirrored=False):
        turns=[100,105,101,110,104,109,106,108,105,107,104.5,106,103]
        prices=[turns[i]+(turns[i+1]-turns[i])*j/7
                for i in range(len(turns)-1) for j in range(7)]+[turns[-1]]
        if mirrored:
            prices=[200-p for p in prices]
        bars=[Bar(i*300,p,p,p,p) for i,p in enumerate(prices)]
        # A wick through the protected level does not count without a close.
        i=81
        bars[i]=bars[i]._replace(l=103.5 if not mirrored else bars[i].l,
                                 h=96.5 if mirrored else bars[i].h)
        return bars

    def test_external_break_ignores_smaller_swings_and_wick_probe(self):
        bars=self.bars()
        self.assertEqual(external_structure(bars[:82],300),[])
        events=external_structure(bars,300)
        self.assertEqual(len(events),1)
        self.assertEqual((events[0]['side'],events[0]['broken'],events[0]['origin']),
                         (-1,104,110))
        self.assertEqual(events[0]['structure'],'external')
        self.assertEqual(events[0]['time'],83*300)
        for i in range(20,len(bars),7):
            self.assertEqual(external_structure(bars[:i],300),
                             [e for e in events if e['time']<=bars[i-1].t+300])

    def test_mirrored_bullish_external_break(self):
        event,=external_structure(self.bars(mirrored=True),300)
        self.assertEqual((event['side'],event['broken'],event['origin']),
                         (1,96,90))

    def test_4h_crt_uses_external_events_for_ready(self):
        data,now=demo()
        cfg=dict(config()['strategies'][0],external_structure=True)
        start=1767225600
        event=dict(side=1,time=start+40*300,origin=95,wick=105,
                   broken=104,kind='CHoCH',structure='external')
        with patch('engine.structure',return_value=([],[])),\
             patch('engine.external_structure',return_value=[event]):
            result=next(x for x in scan(data,'4h',cfg,now) if x['start']==start)
        self.assertEqual(result['signal'],event)
        self.assertEqual(result['ready'],result['validated'])


if __name__=='__main__':
    unittest.main()
