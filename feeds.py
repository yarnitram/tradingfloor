import json, math, time, urllib.request
from engine import Bar, TF

MEXC={'1m':'Min1','5m':'Min5','15m':'Min15','1h':'Min60','4h':'Hour4','1d':'Day1','1w':'Week1'}
BYBIT=dict(zip(TF,['1','5','15','60','240','D','W']))

def get(url):
    with urllib.request.urlopen(url,timeout=12) as response:
        return json.load(response)

def mexc(symbol,tf,now):
    start=now-900*TF[tf]
    j=get(f'https://api.mexc.com/api/v1/contract/kline/{symbol}?interval={MEXC[tf]}&start={start}&end={now}')
    if not j.get('success'): raise ValueError('MEXC rejected request')
    data=j['data']
    return [Bar(int(t),*map(float,row)) for t,*row in zip(*(data[k] for k in ['time','open','high','low','close']),strict=True)]

def bybit(symbol,tf,now):
    pair=symbol.replace('_','')
    j=get(f'https://api.bybit.com/v5/market/kline?category=linear&symbol={pair}&interval={BYBIT[tf]}&limit=900')
    if j['retCode']: raise ValueError('Bybit rejected request')
    return [Bar(int(t)//1000,*map(float,row[:4])) for t,*row in reversed(j['result']['list'])]

def validate(bars,tf,now):
    s=TF[tf]
    if len(bars)<15 or not 0<=now-bars[-1].t<2*s: raise ValueError('Stale or insufficient '+tf)
    for i,b in enumerate(bars):
        if i and b.t-bars[i-1].t!=s: raise ValueError('Missing candles '+tf)
        if not (0<b.l<=min(b.c,b.o)<=max(b.c,b.o)<=b.h<math.inf): raise ValueError('Bad prices')
    return bars

FEEDS={'MEXC':mexc,'Bybit':bybit}

def demo():
    anchor=1767225600
    rows=[]
    last=105
    for i in range(-192,80):
        c=105+2*math.sin(i*.37)
        if 0<=i<48: c=104+1.45*math.sin(i*.41)
        if 18<=i<=34: c=103-3.8*math.sin((i-18)*math.pi/16)
        if i>=48: c=107.8+0.24*(i-48)
        if 56<=i<=62: c=108.5-(i-56)*.95
        if i>62: c=102.8+(i-62)*1.65
        rows.append(Bar(anchor+i*300,last,max(c,last)+.19+.02*math.sin(i),min(c,last)-.19-.02*math.cos(i),c))
        last=c
    def group(n):
        return [Bar(a[0].t,a[0].o,max(x.h for x in a),min(x.l for x in a),a[-1].c)
                for i in range(0,len(rows),n) if (a:=rows[i:i+n])]
    return {'4h':group(48),'15m':group(3),'5m':rows},rows[-1].t+300



