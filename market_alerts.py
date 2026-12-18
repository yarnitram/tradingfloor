"""A single Discord worker claims committed setup changes in short transactions."""
import json
import logging
import sqlite3
import threading
import time

import lifecycle
import paper_journal as journal


def initialize(db, scope):
    db.execute("""CREATE TABLE IF NOT EXISTS delivery(
        scope TEXT, symbol TEXT, setup TEXT, phase TEXT, stamp INTEGER,
        body TEXT, state TEXT, root TEXT, latest TEXT,
        PRIMARY KEY(scope,symbol,setup))""")
    db.execute('CREATE INDEX IF NOT EXISTS due ON delivery(scope,state,stamp)')
    # A POST may have succeeded just before shutdown. Never replay it blindly.
    db.execute("UPDATE delivery SET state='Uncertain' WHERE scope=? AND state='Sending'",(scope,))
    db.commit()


class Alerts:
    def __init__(self, publish, limit=2048, *, path=None, scope='test'):
        self.publish = publish
        self.limit = limit
        self.scope = scope
        self.path = path
        self.wake = threading.Event()
        self.dropped = 0
        if path is None:
            self.db=sqlite3.connect(':memory:')
            initialize(self.db,scope)

    def enqueue(self, db, events):
        for t in events:
            db.execute("""INSERT INTO delivery VALUES(?,?,?,?,?,?,'Queued',NULL,NULL)
                ON CONFLICT(scope,symbol,setup) DO UPDATE SET
                phase=excluded.phase, stamp=excluded.stamp, body=excluded.body, state='Queued'
                WHERE excluded.stamp>=delivery.stamp AND excluded.phase!=delivery.phase""",
                (self.scope,t['symbol'],t['id'],t.get('status','Ready'),t.get('updated',0),json.dumps(t)))
        excess=self.depth(db)-self.limit
        if excess>0:
            db.execute("""UPDATE delivery SET state='Overflow' WHERE rowid IN
                (SELECT rowid FROM delivery WHERE scope=? AND state='Queued'
                 ORDER BY stamp,rowid LIMIT ?)""",(self.scope,excess))
        return max(0,excess)

    def submit(self, events):
        with self.db:
            self.dropped+=self.enqueue(self.db,events)
        self.wake.set()

    def depth(self,db=None):
        return (db or self.db).execute(
            "SELECT count(*) FROM delivery WHERE scope=? AND state='Queued'",(self.scope,)).fetchone()[0]

    @property
    def pending(self):
        return self.depth()

    def claim(self,now):
        batch=[]
        budget=1800
        with self.db:
            self.dropped+=self.db.execute("""UPDATE delivery SET state='Expired'
                WHERE scope=? AND state='Queued' AND stamp<?""",(self.scope,now-600)).rowcount
            rows=self.db.execute("""SELECT body,root FROM delivery
                WHERE scope=? AND state='Queued' AND stamp<=? ORDER BY stamp,rowid LIMIT 8""",
                (self.scope,now)).fetchall()
            for body,root in rows:
                t=json.loads(body)
                if root:
                    t['_root']=root
                if 'levels' in t:
                    budget-=len(lifecycle.line(t))+150
                    if budget<0 and batch:
                        break
                batch.append(t)
                self.db.execute("""UPDATE delivery SET state='Sending'
                    WHERE scope=? AND symbol=? AND setup=?""",(self.scope,t['symbol'],t['id']))
        return batch

    def send(self, now):
        self.wake.clear()
        batch=self.claim(now)
        receipts=[]
        status=journal.digest(batch,now,'Expired',receipts) if batch else 'Expired'
        link=receipts[0] if receipts else None
        state='Queued' if status=='Rate limited' else status
        with self.db:
            for t in batch:
                # A later transition can arrive while the network request is in flight.
                self.db.execute("""UPDATE delivery SET root=coalesce(root,?),latest=coalesce(?,latest),
                    state=CASE WHEN state='Sending' THEN ? ELSE state END
                    WHERE scope=? AND symbol=? AND setup=?""",
                    (link,link,state,self.scope,t['symbol'],t['id']))
        if state not in ('Sent','Queued'):
            self.dropped+=len(batch)
        queued=self.depth()
        if queued:
            self.wake.set()
        self.publish(status,queued,self.dropped)
        return status

    def run(self):
        self.db=sqlite3.connect(self.path,timeout=25)

        while True:
            try:
                if not self.depth():
                    self.wake.wait(30)
                    self.wake.clear()
                    if not self.depth():
                        continue
                time.sleep(3)
                status=self.send(int(time.time()))
                if status=='Rate limited':
                    time.sleep(60)
                elif status not in ('Sent','Expired'):
                    time.sleep(15)
            except Exception as error:
                self.db.rollback()
                logging.error('Delivery worker interrupted (%s)',type(error).__name__)
                self.publish('Interrupted',0,self.dropped)
                time.sleep(10)
