"""Bounded, best-effort delivery of committed paper events."""
from collections import OrderedDict
import threading
import time

import paper_journal as journal


class Alerts:
    def __init__(self, publish, limit=2048):
        self.publish = publish
        self.limit = limit
        self.pending = OrderedDict()
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.dropped = 0

    def submit(self, events):
        with self.lock:
            for event in events:
                key = event['symbol'], event['id']
                self.pending[key] = event
                if len(self.pending) > self.limit:
                    self.pending.popitem(last=False)
                    self.dropped += 1
            if self.pending:
                self.wake.set()

    def depth(self):
        with self.lock:
            return len(self.pending)

    def send(self, now):
        with self.lock:
            batch = []
            while self.pending and len(batch) < 8:
                _, item = self.pending.popitem(last=False)
                if now-600 <= item['updated'] <= now:
                    batch.append(item)
                else:
                    self.dropped += 1
            if not self.pending:
                self.wake.clear()
        status = journal.digest(batch, now, 'Expired') if batch else 'Expired'
        with self.lock:
            if status == 'Rate limited':
                for item in batch:
                    key = item['symbol'], item['id']
                    if len(self.pending) < self.limit:
                        self.pending.setdefault(key,item)
                    elif key not in self.pending:
                        self.dropped += 1
                self.wake.set()
            elif status != 'Sent':
                self.dropped += len(batch)
            queued, dropped = len(self.pending), self.dropped
        self.publish(status,queued,dropped)
        return status

    def run(self):
        while True:
            self.wake.wait()
            time.sleep(3)
            status = self.send(int(time.time()))
            if status == 'Rate limited':
                time.sleep(60)
            elif status not in ('Sent','Expired'):
                time.sleep(15)
