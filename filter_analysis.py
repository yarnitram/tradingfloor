from pathlib import Path
import json,csv,itertools,math
from datetime import datetime,timezone
out=Path('data/filters-20260805')
meta=json.loads((out/'config.json').read_text())
start,end=meta['start'],meta['end']
mid=(start+end)//2
def stamp(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M')
print(stamp(start),stamp(mid),stamp(end))
modes=['Combined','CHoCH','MSS']
filters={'Baseline':lambda r:True,'4h aligned':lambda r:r['bias']['4h']==('Bullish' if r['side']==1 else 'Bearish'),'15m FVG':lambda r:'FVG' in r['zones'],'15m iFVG':lambda r:'iFVG' in r['zones']}
for i in (0,8,16):filters[f'{i:02}-{i+8:02} UTC']=lambda r,i=i:i<=r['ready']//3600%24<i+8
filters.update({'One per symbol':lambda r:True,'One overall':lambda r:True})
def select(rows,label):
    seen=set()
    busy={}
    for r in sorted(rows,key=lambda x:(x['fill'],x['ready'],x['symbol'],x['id'])):
        if not filters[label](r) or r['execution'] in seen: continue
        seen.add(r['execution'])
        k=r['symbol'] if label=='One per symbol' else '*'
        if label.startswith('One') and busy.get(k,0)>=r['fill']:continue
        busy[k]=end if r['status']=='Open' else r['updated']
        yield r
def summarize(a):
    rows=sorted((r for r in a if 'netR' in r),key=lambda r:(r['updated'],r['symbol'],r['execution']))
    v=[r['netR'] for r in rows]
    eq=[0,*itertools.accumulate(v)]
    dd=max(p-x for p,x in zip(itertools.accumulate(eq,max),eq))
    streak=max([0]+[len(list(g)) for k,g in itertools.groupby(v,lambda x:x<0) if k])
    first=sum(r['netR'] for r in rows if r['updated']<=mid)
    btc=sum(r['netR'] for r in rows if r['symbol']=='BTC_USDT')
    gross=sum(r['R'] for r in rows)
    return dict(n=len(rows),excluded=len(a)-len(rows),wins=sum(x>0 for x in v),gross=gross,net=eq[-1],first=first,second=eq[-1]-first,btc=btc,eth=eq[-1]-btc,dd=dd,streak=streak,double=2*eq[-1]-gross)
summary=[]
ledger=[]
for mode in modes:
    rows=sum([json.loads((out/f'{sym}-{mode}.json').read_text()) for sym in ['BTC_USDT','ETH_USDT']],[])
    for label in filters:
        a=list(select(rows,label))
        assert len(set(r['execution'] for r in a))==len(a)
        if label.startswith('One'):
            for j,r in enumerate(a):
                assert all(x['updated']<r['fill'] and x['status']!='Open' for x in a[:j] if label=='One overall' or r['symbol']==x['symbol'])
        m=summarize(a)
        summary.append(dict(mode=mode,rule=label,**m))
        for r in a:
            ledger.append(dict(mode=mode,rule=label,symbol=r['symbol'],readyUTC=stamp(r['ready']),fillUTC=stamp(r['fill']),eventUTC=stamp(r['updated']),side=r['side'],signal=r['signal']['kind'],bias=r['bias']['4h'],zones=' '.join(r['zones']),status=r['status'],netR=r.get('netR',''),execution=r['execution']))
        print(mode,label,*[round(m[k],2) for k in ['n','net','first','second','dd','double']])
for name,table in [('comparison',summary),('ledger',ledger)]:
    with (out/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=table[0].keys())
        w.writeheader()
        w.writerows(table)

