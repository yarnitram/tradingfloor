"""Bounded, paced public candle cache. Never substitute ticks for closed candles."""
import json
import time
import threading
import logging
import zlib
import urllib.error
import ssl
from pathlib import Path
from feeds import get, validate, MEXC, MEXC_HOSTS
from engine import TF, Bar


class Pacer:
    def __init__(self):
        self.lock = threading.Lock()
        self.next = 0

    def wait(self):
        with self.lock:
            time.sleep(max(0, self.next-time.monotonic()))
            self.next = time.monotonic()+0.19

    def throttle(self):
        with self.lock:
            self.next = max(self.next,time.monotonic()+30)


pacer = Pacer()


def fetch(symbol, frame, start, now):
    path = f'/api/v1/contract/kline/{symbol}?interval={MEXC[frame]}&start={start}&end={now}'
    for host in MEXC_HOSTS:
        pacer.wait()
        try:
            payload = get('https://'+host+path)
            if payload.get('success') is not True:
                raise RuntimeError('exchange rejected query')
            data = payload['data']
            bars = [Bar(int(t),*map(float,row)) for t,*row in
                    zip(*(data[k] for k in ('time','open','high','low','close')),strict=True)]
            if not bars:
                raise ValueError('No history')
            if any(b.t%TF[frame] or b.t>now or not 0<b.l<=min(b.o,b.c)<=max(b.o,b.c)<=b.h<float('inf') for b in bars):
                raise ValueError('Invalid candle')
            if bars[-1].t<=now-2*TF[frame]:
                raise ValueError('Stale candle')
            return bars
        except (ValueError,OSError,KeyError,TypeError) as exc:
            if isinstance(exc,urllib.error.HTTPError):
                if exc.code==429:
                    pacer.throttle()
                if exc.code not in (500,502,503,504):
                    raise
            if host==MEXC_HOSTS[-1] or isinstance(getattr(exc,'reason',exc),ssl.SSLCertVerificationError):
                raise
            logging.warning('Public candle fallback %s %s: %s',symbol,frame,type(exc).__name__)


def load(path):
    if not path.exists():
        return {}
    obj = json.loads(zlib.decompress(path.read_bytes()))
    return {tf:[Bar(*b) for b in seq] for tf,seq in obj.items()}


def merge(old, new, frame, now):
    by_time = {b.t:b for b in old}
    by_time.update((b.t,b) for b in new)
    rows = [by_time[t] for t in sorted(by_time)[-900:]]
    return validate(rows,frame,now)


def update(root,symbol):
    path = root/(symbol+'.z')
    old = load(path)
    data = {}
    for tf in ('4h','15m','5m'):
        now = int(time.time())
        sec = TF[tf]
        recent = old.get(tf,[])
        boundary = now//sec*sec
        if recent and recent[-1].t==boundary and tf!='5m':
            data[tf]=recent
            continue
        since = max(boundary-899*sec, recent[-1].t-sec if recent else 0)
        try:
            data[tf]=merge(recent,fetch(symbol,tf,since,now),tf,now)
        except ValueError as exc:
            if recent and 'Missing candles' in str(exc):
                data[tf]=merge([],fetch(symbol,tf,boundary-899*sec,now),tf,now)
            else:
                raise
    tmp=path.with_suffix('.partial')
    tmp.write_bytes(zlib.compress(json.dumps(data,separators=(',',':')).encode(),1))
    tmp.replace(path)
    return data


def seed(root):
    from concurrent.futures import ThreadPoolExecutor
    from universe import refresh
    root.mkdir(exist_ok=True,parents=True)
    pairs=refresh(root.parent/'universe.json')['symbols']
    def work(sym):
        try:
            update(root,sym)
            return True
        except Exception as exc:
            print(sym,type(exc).__name__,str(exc)[:80],flush=True)
            return False
    with ThreadPoolExecutor(6) as pool:
        print('Seeded',sum(pool.map(work,pairs)),'of',len(pairs),flush=True)


if __name__=='__main__':
    seed(Path('data/market-v2/candles'))
