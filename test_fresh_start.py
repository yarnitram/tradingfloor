import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fresh_start
from engine import Bar, structure
from feeds import demo
from market_monitor import analyze


class Reset(unittest.TestCase):
    def test_rule_activation_survives_restart(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            with patch('fresh_start.time.time',return_value=1234):
                self.assertEqual(fresh_start.activation(p,'pivot3'),1234)
            with patch('fresh_start.time.time',return_value=5678):
                self.assertEqual(fresh_start.activation(p,'pivot3'),1234)
            self.assertEqual(fresh_start.cutoff(p,'pivot3'),1234)

    def test_persistent(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            self.assertEqual(fresh_start.cutoff(p),0)
            (p/'new_since').write_text('1250')
            self.assertEqual(fresh_start.cutoff(p),1250)
            (p/'new_since_4h').write_text('1500')
            self.assertEqual(fresh_start.cutoff(p,'4h'),1500)
            self.assertEqual(fresh_start.cutoff(p,'1d'),1250)
            self.assertEqual(fresh_start.cutoff(p),1250)
            (p/'new_since').write_text('bad')
            with self.assertRaises(ValueError):
                fresh_start.cutoff(p)

    def test_cutoff(self):
        self.assertFalse(fresh_start.eligible(dict(close=99,updated=110),100))
        self.assertFalse(fresh_start.eligible(dict(close=110,updated=90),100))
        self.assertTrue(fresh_start.eligible(dict(close=100,updated=100),100))
        self.assertFalse(fresh_start.eligible(dict(close=110,updated=115,
            events=[['Potential',95],['Confirmed',110],['Ready',115]]),100))
        self.assertTrue(fresh_start.eligible(dict(close=110,updated=115,
            events=[['Potential',101],['Confirmed',110],['Ready',115]]),100))

    def test_replay_does_not_revive_previous_setups(self):
        data,now=demo()
        first=data['4h'][0].t
        data['4h']=[Bar(first-i*14400,105,106,104,105) for i in range(25,0,-1)]+data['4h']
        internal,_=structure(data['5m'],300)
        with patch('engine.external_structure',return_value=internal):
            before,trades,_=analyze(data,now,True)
            self.assertTrue(trades)
            after,trades,_=analyze(data,now,True,now)
        self.assertFalse(trades)
        self.assertFalse(after['active'])
        self.assertFalse(after['_milestones'])
        self.assertEqual(after['atr'],before['atr'])
