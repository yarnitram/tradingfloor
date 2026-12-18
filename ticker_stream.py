"""Single public connection. Initial snapshot followed by partial ticker updates."""
import gzip
import json
import logging
import math
import random
import threading
import time

WS = 'wss://contract.mexc.com/edge'


def decode(raw, now):
    if isinstance(raw, bytes) and raw.startswith(b'\x1f\x8b'):
        raw = gzip.decompress(raw)
    msg = json.loads(raw)
    if msg.get('channel') != 'push.tickers':
        return {}
    ts = int(msg.get('ts', now*1000))//1000
    if abs(ts-now)>45:
        raise ValueError('stale ticker frame')
    prices = {}
    for item in msg['data']:
        try:
            price = float(item['lastPrice'])
            if math.isfinite(price) and price>0:
                prices[item['symbol']] = price
        except (KeyError, TypeError, ValueError):
            continue
    return prices


class Tickers:
    def __init__(self):
        self.lock = threading.Lock()
        self.prices = {}
        self.frames = self.received = self.last = self.disconnects = 0
        self.connected = False

    def ingest(self, raw, now):
        updates = decode(raw, now)
        with self.lock:
            self.received += len(raw)
            if updates:
                self.last = now
                self.frames += 1
                self.connected = True
            for symbol, price in updates.items():
                if not symbol.endswith('_USDT'):
                    continue
                stamp = now//14400*14400
                prev = self.prices.get(symbol)
                low, high = (prev[2],prev[3]) if prev and prev[0]>=stamp else (price,price)
                self.prices[symbol] = (now,price,min(low,price),max(high,price))

    def snapshot(self):
        with self.lock:
            return self.prices.copy(),dict(connected=self.connected,last=self.last,
                frames=self.frames,disconnects=self.disconnects,wire_bytes=self.received)

    def run(self):
        from websockets.sync.client import connect
        delay = 1
        while True:
            try:
                with connect(WS,open_timeout=12,close_timeout=3,max_size=4194304,
                             ping_interval=None) as ws:
                    ws.send(json.dumps(dict(method='sub.tickers',gzip=True)))
                    ping = started = time.monotonic()
                    good = self.frames
                    while True:
                        raw = ws.recv(timeout=20)
                        self.ingest(raw,int(time.time()))
                        tick = time.monotonic()
                        if self.frames>good:
                            started, good, delay = tick,self.frames,1
                        elif tick-started>22:
                            raise TimeoutError('ticker heartbeat missing')
                        if tick-ping>=12:
                            ws.send('{"method":"ping"}')
                            ping = tick
            except Exception as exc:
                with self.lock:
                    self.connected = False
                    self.disconnects += 1
                logging.warning('Ticker reconnect: %s',type(exc).__name__)
                time.sleep(delay+random.random())
                delay = min(delay*2,60)
