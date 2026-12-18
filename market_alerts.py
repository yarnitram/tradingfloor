"""A single Discord worker claims committed setup changes in short transactions."""
import json
import logging
import sqlite3
import threading
import time

import lifecycle
import discord_routes as routing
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
    def __init__(self, publish, limit=2048, *, path=None, scope='test', routes=None):
        self.publish = publish
        self.limit = limit
        self.scope = scope
        self.path = path
        self.routes = routes or {routing.DEFAULT:scope}
        self.buckets = tuple(dict.fromkeys(self.routes.values()))
        self.where = 'scope IN ('+','.join('?' for _ in self.buckets)+')'
        self.wake = threading.Event()
        self.dropped = 0
        if path is None:
            self.db=sqlite3.connect(':memory:')
            for bucket in self.buckets:
                initialize(self.db,bucket)

    def enqueue(self, db, events):
        for t in events:
            bucket=routing.scope_for(t,self.routes)
            if not bucket:
                continue
            db.execute("""INSERT INTO delivery VALUES(?,?,?,?,?,?,'Queued',NULL,NULL)
                ON CONFLICT(scope,symbol,setup) DO UPDATE SET
                phase=excluded.phase, stamp=excluded.stamp, body=excluded.body, state='Queued'
                WHERE excluded.stamp>=delivery.stamp AND excluded.phase!=delivery.phase""",
                (bucket,t['symbol'],t['id'],t.get('status','Ready'),t.get('updated',0),json.dumps(t)))
        excess=self.depth(db)-self.limit
        if excess>0:
            db.execute(f"""UPDATE delivery SET state='Overflow' WHERE rowid IN
                (SELECT rowid FROM delivery WHERE {self.where} AND state='Queued'
                 ORDER BY stamp,rowid LIMIT ?)""",(*self.buckets,excess))
        return max(0,excess)

    def submit(self, events):
        with self.db:
            self.dropped+=self.enqueue(self.db,events)
        self.wake.set()

    def depth(self,db=None):
        return (db or self.db).execute(
            f"SELECT count(*) FROM delivery WHERE {self.where} AND state='Queued'",self.buckets).fetchone()[0]

    @property
    def pending(self):
        return self.depth()

    def claim(self,now):
        batch=[]
        budget=1800
        with self.db:
            self.dropped+=self.db.execute(f"""UPDATE delivery SET state='Expired'
                WHERE {self.where} AND state='Queued' AND stamp<?""",(*self.buckets,now-600)).rowcount
            rows=self.db.execute(f"""SELECT body,root,scope FROM delivery
                WHERE scope=(SELECT scope FROM delivery WHERE {self.where}
                AND state='Queued' AND stamp<=? ORDER BY stamp,rowid LIMIT 1)
                AND state='Queued' AND stamp<=? ORDER BY stamp,rowid LIMIT 8""",
                (*self.buckets,now,now)).fetchall()
            for body,root,bucket in rows:
                self.claimed=bucket
                t=json.loads(body)
                if routing.target(t) is None:
                    self.db.execute("""UPDATE delivery SET state='Suppressed'
                        WHERE scope=? AND symbol=? AND setup=?""",
                        (bucket,t['symbol'],t['id']))
                    continue
                if not root and len(self.buckets)>1:
                    first=self.db.execute(f"""SELECT root FROM delivery WHERE {self.where}
                        AND symbol=? AND setup=? AND root IS NOT NULL ORDER BY stamp,rowid LIMIT 1""",
                        (*self.buckets,t['symbol'],t['id'])).fetchone()
                    if first:
                        root=first[0]
                if root:
                    t['_root']=root
                if 'levels' in t or 'range' in t:
                    budget-=len(lifecycle.line(t))+150
                    if budget<0 and batch:
                        break
                batch.append(t)
                self.db.execute("""UPDATE delivery SET state='Sending'
                    WHERE scope=? AND symbol=? AND setup=?""",(bucket,t['symbol'],t['id']))
        return batch

    def send(self, now):
        self.wake.clear()
        batch=self.claim(now)
        receipts=[]
        status='Expired'
        if batch:
            route=next(k for k,v in self.routes.items() if v==self.claimed)
            destination=(routing.CRT if route in routing.STAGES else
                         routing.WATCH if route in routing.WATCH_STAGES else route)
            kwargs={} if destination==routing.DEFAULT else {'destination':destination}
            status=journal.digest(batch,now,'Expired',receipts,**kwargs)
        link=receipts[0] if receipts else None
        state='Queued' if status=='Rate limited' else status
        with self.db:
            for t in batch:
                # A later transition can arrive while the network request is in flight.
                self.db.execute("""UPDATE delivery SET root=coalesce(root,?),latest=coalesce(?,latest),
                    state=CASE WHEN state='Sending' THEN ? ELSE state END
                    WHERE scope=? AND symbol=? AND setup=?""",
                    (t.get('_root') or link,link,state,self.claimed,t['symbol'],t['id']))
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
