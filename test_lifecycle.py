import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from lifecycle import stages, timeline, line
from market_alerts import Alerts, initialize
import paper_journal as journal


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.q=Alerts(MagicMock())
        self.db=self.q.db
        self.addCleanup(self.db.close)
        self.t=dict(symbol='GOAT_USDT',id='4h-1200-1',ready=1000,updated=1000,
                    expires=11000,side=1,status='Ready',atr=1,levels=dict(entry=10,sl=9,tp=13))
        self.url='https://discord.com/channels/111/222/333'

    def test_stages(self):
        t=dict(self.t,status='TP',updated=1900,fill=1300,R=3)
        self.assertEqual(stages(t),[('Ready',1000),('Entry filled',1300),('TP',1900)])
        self.assertIn('+3.00R',line(t))
        self.assertNotIn('filled',line(dict(self.t,status='Expired')))
        self.assertNotIn('First alert',line(dict(t,_root='https://example.invalid')))

    @patch.dict(os.environ,{'TFMARKET_DISCORD_WEBHOOK':'https://discord.com/api/webhooks/123/dummy'})
    @patch('urllib.request.build_opener')
    def test_link_and_duplicate(self,opener):
        send=opener.return_value.open
        def reply(data):
            result=MagicMock()
            result.__enter__.return_value.status=200
            result.__enter__.return_value.read.return_value=json.dumps(data).encode()
            return result
        with patch('lifecycle._guilds',{}):
            send.side_effect=[reply(dict(id='333',channel_id='222')),
                              reply(dict(channel_id='222',guild_id='111')),
                              reply(dict(id='444',channel_id='222'))]
            self.q.submit([self.t])
            self.assertEqual(self.q.send(1001),'Sent')
            self.assertTrue(send.call_args_list[0].args[0].full_url.endswith('?wait=true'))
            self.q.submit([self.t])
            self.assertEqual(self.q.depth(),0)
            self.q.submit([dict(self.t,fill=1200,status='Open',updated=1200)])
            self.assertEqual(self.q.send(1201),'Sent')
            message=json.loads(send.call_args.args[0].data)['content']
            self.assertIn(self.url,message)
            self.assertIn('Entry filled',message)
            self.assertEqual(self.db.execute('SELECT root,latest FROM delivery').fetchone(),
                             (self.url,self.url[:-3]+'444'))

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.db'
            for step in range(3):
                db=sqlite3.connect(path)
                try:
                    initialize(db,'test')
                    if step==0:
                        self.q.enqueue(db,[self.t])
                        db.commit()
                    elif step==1:
                        self.assertEqual(self.q.depth(db),1)
                        db.execute("UPDATE delivery SET state='Sending'")
                        db.commit()
                    else:
                        self.assertEqual(self.q.depth(db),0)
                        self.assertEqual(db.execute('SELECT state FROM delivery').fetchone()[0],'Uncertain')
                finally:
                    db.close()

    def test_rollback_and_scope(self):
        cohort=journal.initialize(self.db,{},0)
        events=journal.record(self.db,cohort,'GOAT_USDT',[self.t],[],1000)
        self.q.enqueue(self.db,events)
        self.db.rollback()
        self.assertFalse(self.q.depth())
        self.assertFalse(timeline(self.db,cohort[0],'test')['items'])
        self.q.submit(events)
        other=Alerts(MagicMock(),scope='other',path='unused')
        self.assertFalse(other.depth(self.db))
        self.assertEqual(self.q.depth(),1)

    @patch('market_alerts.journal.digest')
    def test_new_state_during_post(self,digest):
        def post(batch,now,last,receipts):
            self.q.submit([dict(self.t,updated=1100,fill=1100,status='Open')])
            receipts.append(self.url)
            return 'Sent'
        digest.side_effect=post
        self.q.submit([self.t])
        self.q.send(1001)
        self.assertEqual(self.q.depth(),1)
        self.assertEqual(self.q.claim(1101)[0]['_root'],self.url)

    def test_page(self):
        cohort=journal.initialize(self.db,{},0)
        for i in range(26):
            journal.record(self.db,cohort,'PAIR'+str(i),[self.t],[],1000)
        page=timeline(self.db,cohort[0],'test')
        self.assertTrue(page['more'])
        self.assertEqual(len(page['items']),25)
        self.assertEqual(len(timeline(self.db,cohort[0],'test',offset=25)['items']),1)
        self.assertEqual(len(timeline(self.db,cohort[0],'test','pair25','Ready')['items']),1)
        self.assertFalse(timeline(self.db,cohort[0],'test',phase='SL')['items'])
        with self.assertRaises(ValueError):
            timeline(self.db,cohort[0],'test',"%'")
