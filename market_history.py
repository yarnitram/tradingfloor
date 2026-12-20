"""Bounded, paced public candle cache. Never substitute ticks for closed candles."""
import json
import time
import threading
import logging
import zlib
import urllib.error
import ssl
import http.client
import urllib.request
from pathlib import Path
from feeds import validate, MEXC, MEXC_HOSTS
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
_tls = ssl.create_default_context()
_connections = threading.local()


def get(url):
    # One verified connection per worker and host. Discard broken sockets.
    req = urllib.request.Request(url)
    if req.type != 'https' or req.host not in MEXC_HOSTS:
        raise ValueError('Unexpected candle host')
    pool = getattr(_connections,'pool',None)
    if pool is None:
        pool = _connections.pool = {}
    conn = pool.get(req.host)
    if conn is None:
        conn = pool[req.host] = http.client.HTTPSConnection(req.host, timeout=12, context=_tls)
    try:
        conn.request('GET',req.selector,headers={'User-Agent':'TradingFloor/1.0'})
        with conn.getresponse() as response:
            if response.status != 200:
                raise urllib.error.HTTPError(url,response.status,response.reason,response.headers,None)
            return json.loads(response.read())
    except Exception:
        pool.pop(req.host,None)
        conn.close()
        raise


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
        except (ValueError,OSError,KeyError,TypeError,http.client.HTTPException) as exc:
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


def roll(recent, small, tf, now, source_step=300):
    """Rebuild overlapping higher bars from a contiguous lower-frame cache."""
    sec=TF[tf]
    if not recent or not small or recent[-1].t<small[0].t:
        return None
    base=recent[-1].t
    if small[-1].t<now//source_step*source_step:
        return None
    chunks={}
    for b in small:
        if b.t>=base:
            chunks.setdefault(b.t//sec*sec,[]).append(b)
    if not chunks or base not in chunks:
        return None
    folded=[]
    for t,part in chunks.items():
        if part[0].t!=t or (t<now//sec*sec and part[-1].t+source_step!=t+sec):
            return None
        folded.append(Bar(t,part[0].o,max(x.h for x in part),min(x.l for x in part),part[-1].c))
    return merge(recent,folded,tf,now)


def update(root,symbol):
    path = root/(symbol+'.z')
    old = load(path)
    data = {}
    for tf in ('5m','15m','1h','4h','1d'):
        now = int(time.time())
        sec = TF[tf]
        recent = old.get(tf,[])
        boundary = now//sec*sec
        if tf!='5m':
            source='15m' if tf=='1d' else '5m'
            rolled=roll(recent,data[source],tf,now,TF[source])
            if rolled:
                data[tf]=rolled
                continue
        since = max(boundary-899*sec, recent[-1].t-sec if recent else 0)
        try:
            data[tf]=merge(recent,fetch(symbol,tf,since,now),tf,now)
        except ValueError as exc:
            if recent and 'Missing candles' in str(exc):
                try:
                    data[tf]=merge([],fetch(symbol,tf,boundary-899*sec,now),tf,now)
                    continue
                except Exception:
                    if tf not in ('1h','1d'):
                        raise
            elif tf not in ('1h','1d'):
                raise
            data[tf]=recent
            logging.warning('Optional %s history unavailable for %s',tf,symbol)
        except Exception:
            if tf not in ('1h','1d'):
                raise
            data[tf]=recent
            logging.warning('Optional %s history unavailable for %s',tf,symbol)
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
