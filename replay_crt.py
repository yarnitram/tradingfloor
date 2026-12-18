from engine import Bar,TF,scan,structure
from feeds import validate
from costs import enrich
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
import json,csv
from math import isclose
out=Path('data/replay-20261217')
settings=json.loads(Path('settings.json').read_text())
cfg=settings['strategies'][0]
assert (cfg['entry'],cfg['sl'],cfg['tp'],cfg['hours'])==(.382,1.05,-2,24)
def stamp(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M') if t else ''
def group(b,n):
    return [Bar(v[0].t,v[0].o,max(x.h for x in v),min(x.l for x in v),v[-1].c) for i in range(0,len(b),n) if len(v:=b[i:i+n])==n]
allrows=[]
for sym in ['BTC_USDT','ETH_USDT']:
    bars=validate([Bar(*b) for b in json.loads((out/f'{sym}.json').read_text())],'5m',1797552000)
    data={'5m':bars,'15m':group(bars,3),'4h':group(bars,48)}
    end=bars[-1].t+300
    start=end-30*86400
    assert len(bars)==37*288 and bars[0].t%14400==0
    rows=[r for r in scan(data,'4h',cfg,end) if r['start']>=start]
    print(sym,stamp(start),stamp(end),Counter(r['status'] for r in rows),flush=True)
    if sym=='BTC_USDT':
        window=[x for x in bars if '2026-11-24 06:30'<=stamp(x.t)<'2026-11-24 15:15']
        print('chart',min(x.l for x in window),max(x.h for x in window),window[-1].c)
        print([(stamp(e['time']),e['kind'],e['broken']) for e in structure(bars,300)[0] if window[0].t<=e['time']<=window[-1].t+300])
        print([(stamp(r['start']),r['status'],stamp(r.get('ready'))) for r in rows if window[0].t-14400<=r['start']<=window[-1].t])
    for r in rows:
        if 'ready' in r:
            t=r['ready']
            cut={k:[x for x in v if x.t+TF[k]<=t] for k,v in data.items()}
            q=next(x for x in scan(cut,'4h',cfg,t) if x['id']==r['id'])
            assert q['status']=='Ready' and all(q[k]==r[k] for k in ['ready','signal','levels','bias','zones'])
            e=r['signal']
            candle=bars[(e['time']-bars[0].t)//300-1]
            d=r['side']
            assert (candle.c-e['broken'])*d>0 and e['kind']==('MSS' if abs(candle.c-candle.o)>.6*(candle.h-candle.l) else 'CHoCH')
            assert all(isclose(r['levels'][k],e['wick']+(e['origin']-e['wick'])*v) for k,v in [('entry',.382),('sl',1.05),('tp',-2)])
            l=r['levels']
            filled=None
            state='Expired' if end>=r['expires'] else 'Ready'
            for b in bars[(t-bars[0].t)//300:]:
                if filled is None:
                    if b.t>=r['expires']:break
                    if (b.l>l['entry'] if d==1 else b.h<l['entry']):continue
                    filled=b.t+300
                    state='Open'
                stop=b.l<=l['sl'] if d==1 else b.h>=l['sl']
                tp=b.h>=l['tp'] if d==1 else b.l<=l['tp']
                if stop or tp:
                    state='Ambiguous' if tp and (stop or filled==b.t+300) else ('TP' if tp else 'SL')
                    assert r['updated']==b.t+300
                    break
            assert (state,filled)==(r['status'],r.get('fill'))
        r.update(symbol=sym,exchange='MEXC',id='MEXC-'+sym+'-v1-'+r['id'])
    enrich(rows,settings['paper_costs'])
    print('verified',Counter(r['signal']['kind'] for r in rows if 'ready' in r))
    allrows.extend(rows)
(out/'setups.json').write_text(json.dumps(dict(settings=settings,rows=allrows)))
distinct={r['execution']:r for r in allrows if 'execution' in r}
trades=sorted(distinct.values(),key=lambda r:r['updated'])
with (out/'fills.csv').open('w',newline='') as f:
    w=csv.writer(f)
    w.writerow('symbol side trigger readyUTC fillUTC lastEventUTC entry stop target status grossR feesR slippageR fundingR netR'.split())
    for r in trades:
        w.writerow([r['symbol'],'long' if r['side']==1 else 'short',r['signal']['kind'],stamp(r['ready']),stamp(r['fill']),stamp(r['updated']),*[r['levels'][k] for k in ('entry','sl','tp')],r['status'],*[r.get(k,'') for k in ('R','feeR','slippageR','fundingR','netR')]])
for sym in ['BTC_USDT','ETH_USDT','both']:
    a=[r for r in trades if sym in (r['symbol'],'both')]
    print(sym,Counter(r['status'] for r in a),[round(sum(r.get(k,0) for r in a),3) for k in ['R','netR']])

