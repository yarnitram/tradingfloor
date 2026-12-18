from pathlib import Path
import json,csv,math
from collections import Counter
from datetime import datetime,timezone
from engine import Bar
src=Path('data/filters-20260805')
out=Path('data/engine-audit')
out.mkdir(exist_ok=True)
def stamp(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M')
def reference(b):
    latest={}
    threshold={}
    seen=set()
    bias=0
    events={}
    for i,x in enumerate(b):
        if i<10:continue
        w=b[i-10:i+1]
        for d in [1,-1]:
            prices=[d*(z.h if d==1 else z.l) for z in w]
            if prices[5]==max(prices) and prices.count(prices[5])==1:
                latest[d]=(i-5,d*prices[5])
                if bias!=-d:threshold[d]=latest[d]
        if len(latest)<2:continue
        for d in [1,-1]:
            j,price=threshold[d]
            if (d,j) in seen or d*(x.c-price)<=0:continue
            seen.add((d,j))
            origin,anchor=latest[-d]
            wick=x.h if d==1 else x.l
            if bias!=d and d*(wick-anchor)>0:
                events[x.t+300]=(d,price,origin,anchor,wick,j,latest[d][0])
            bias=d
            threshold[-d]=latest[-d]
            threshold[d]=latest[d]
            break
    return events
records=[]
samples={}
for sym in ['BTC_USDT','ETH_USDT']:
    b=[Bar(*x) for x in json.loads((src/f'{sym}.json').read_text())]
    ref=reference(b)
    for r in json.loads((src/f'{sym}-Combined.json').read_text()):
        def ix(t):return (t-b[0].t)//300
        a=ix(r['start'])
        prev=b[a-48:a]
        low,high=min(z.l for z in prev),max(z.h for z in prev)
        assert [low,high]==r['range']
        cur=b[a:a+48]
        d=r['side']
        assert low<cur[-1].c<high
        assert (min(z.l for z in cur)<low)==(d==1)
        assert (max(z.h for z in cur)>high)==(d==-1)
        sweep=next(z.t+300 for z in cur if (z.l<low if d==1 else z.h>high))
        assert sweep==r['events'][0][1]
        e=r['signal']
        t=e['time']
        j=ix(t)-1
        x=b[j]
        side,broken,k,anchor,wick,p,latest=ref[t]
        assert (d,e['broken'],e['origin'],e['wick'])==(side,broken,anchor,wick)
        assert t>=sweep and r['ready']==max(t,r['close']) and r['close']==cur[-1].t+300
        assert max(k,p)+5<=j and (x.c-broken)*d>0
        assert e['kind']==('MSS' if abs(x.c-x.o)>.6*(x.h-x.l) else 'CHoCH')
        for key,v in [('entry',.382),('sl',1.05),('tp',-2)]:
            assert math.isclose(r['levels'][key],anchor*v+wick*(1-v),abs_tol=1e-8)
        def touched(z):return z.l<=r['levels']['entry'] if d==1 else z.h>=r['levels']['entry']
        assert not any(touched(z) for z in b[ix(t):ix(r['ready'])])
        assert next(z.t+300 for z in b[ix(r['ready']):ix(r['fill'])] if touched(z))==r['fill']<=r['expires']
        beyond=[z for z in b[k+1:j+1] if (z.l<anchor if d==1 else z.h>anchor)]
        past_stop=any((z.l<=r['levels']['sl'] if d==1 else z.h>=r['levels']['sl']) for z in beyond)
        flag='past_stop' if past_stop else ('past_anchor' if beyond else 'intact')
        records.append(dict(symbol=sym,execution=r['execution'],crtUTC=stamp(r['start']),sweepUTC=stamp(sweep),signalUTC=stamp(t),kind=e['kind'],side=d,anchorUTC=stamp(b[k].t),anchor=anchor,wick=wick,protected=broken,protectedDiffers=p!=latest,early=r['early'],sameBar=t==sweep,flag=flag,**r['levels']))
        if j-k<85 and j-k>6 and (flag,d) not in samples:
            samples[flag,d]=dict(record=records[-1],bars=b[max(0,k-7):j+5],anchorIndex=7,signalIndex=j-k+7)
with (out/'audit.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=records[0].keys())
    w.writeheader()
    w.writerows(records)
(out/'examples.json').write_text(json.dumps(list(samples.values())))
unique={r['execution']:r for r in records}
for a in [records,list(unique.values())]:
    print(len(a),Counter(r['flag'] for r in a),Counter(r['kind'] for r in a),{k:sum(r[k] for r in a) for k in ['protectedDiffers','early','sameBar']})
print(list(samples))
