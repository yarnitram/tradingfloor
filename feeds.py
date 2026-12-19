import json, math, time, urllib.request, urllib.error, ssl, logging, http.client
from engine import Bar, TF

MEXC={'1m':'Min1','5m':'Min5','15m':'Min15','1h':'Min60','4h':'Hour4','1d':'Day1','1w':'Week1'}
BYBIT={'1m':'1','5m':'5','15m':'15','1h':'60','2h':'120',
       '4h':'240','1d':'D','1w':'W'}

def get(url):
    with urllib.request.urlopen(url,timeout=12) as response:
        return json.load(response)

MEXC_HOSTS=('api.mexc.com','api.mexc.co')

def _candles(host,symbol,tf,now,check):
    start=now-900*TF[tf]
    url=f'https://{host}/api/v1/contract/kline/{symbol}?interval={MEXC[tf]}&start={start}&end={now}'
    j=get(url)
    if not isinstance(j,dict): raise ValueError('Malformed MEXC response')
    if j.get('success') is not True: raise RuntimeError('MEXC rejected request')
    data=j['data']
    bars=[Bar(int(t),*map(float,row)) for t,*row in zip(*(data[k] for k in ['time','open','high','low','close']),strict=True)]
    if not bars: raise ValueError('Empty MEXC data')
    return validate(bars,tf,now) if check else bars

def mexc(symbol,tf,now,*,check=False):
    # Never retry access denials, throttling or certificate failures on another host.
    for host in MEXC_HOSTS:
        try:
            bars=_candles(host,symbol,tf,now,check)
        except (OSError,http.client.HTTPException,ValueError,KeyError,TypeError,OverflowError) as err:
            if isinstance(err,urllib.error.HTTPError) and err.code not in (500,502,503,504): raise
            if isinstance(getattr(err,'reason',err),ssl.SSLCertVerificationError): raise
            if host==MEXC_HOSTS[-1]:
                raise ValueError(f'MEXC both feeds failed: {first_error}, {type(err).__name__}: {err}') from err
            first_error=type(err).__name__
            logging.warning('MEXC %s %s %s failed (%s), trying %s',symbol,tf,host,first_error,MEXC_HOSTS[-1])
        else:
            if host!=MEXC_HOSTS[0]: logging.warning('MEXC %s %s using %s',symbol,tf,host)
            return bars

def mexc_live(symbol,tf,now):
    return mexc(symbol,tf,now,check=True)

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

FEEDS={'MEXC':mexc_live,'Bybit':bybit}

def demo():
    anchor=1767225600
    rows=[]
    last=105
    for i in range(-912,128):
        j=i if i<48 else i-48
        c=105+2*math.sin(j*.37)
        if j==-49: c=110
        if 0<=j<48: c=104+1.45*math.sin(j*.41)
        if 18<=j<=34: c=103-3.8*math.sin((j-18)*math.pi/16)
        if 48<=i<96: c=104.8+0.25*math.sin((i-48)*.23)
        if i>=96: c=107.8+0.24*(j-48)
        if 56<=j<=62 and i>=96: c=108.5-(j-56)*.35
        if j>62 and i>=96: c=106.4+(j-62)*1.65
        rows.append(Bar(anchor+i*300,last,max(c,last)+.19+.02*math.sin(i),min(c,last)-.19-.02*math.cos(i),c))
        last=c
    def group(n):
        return [Bar(a[0].t,a[0].o,max(x.h for x in a),min(x.l for x in a),a[-1].c)
                for i in range(0,len(rows),n) if (a:=rows[i:i+n])]
    return {'4h':group(48),'15m':group(3),'5m':rows},rows[-1].t+300



