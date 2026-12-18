from pathlib import Path
import engine,json,csv,hashlib
from engine import Bar,TF
from costs import enrich
from feeds import validate
from datetime import datetime,timezone
from unittest.mock import patch
from collections import Counter
out=Path("data/holdout-20261110")
end=1797552000-37*86400
start=end-90*86400
def stamp(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M')
def group(b,n):
    assert len(b)%n==0
    return [Bar(v[0].t,v[0].o,max(x.h for x in v),min(x.l for x in v),v[-1].c) for i in range(0,len(b),n) if (v:=b[i:i+n])]
cfg=json.loads(Path('settings.json').read_text())
s=cfg['strategies'][0]
assert (s['entry'],s['sl'],s['tp'],s['hours'])==(.382,1.05,-2,24)
modes=['Combined','CHoCH','MSS']
def metrics(a):
    peak=dd=eq=run=worst=wins=0
    curve=[(start,0)]
    for t,r in sorted(a,key=lambda x:x[0]):
        eq+=r
        peak=max(peak,eq)
        dd=max(dd,peak-eq)
        run=run+1 if r<0 else 0
        worst=max(worst,run)
        wins+=r>0
        curve.append((t,eq))
    return dict(n=len(a),wins=wins,net=eq,dd=dd,streak=worst,curve=curve+[(end,eq)])
def test():
    m=metrics([(4,3),(2,-2),(3,-1),(1,1),(5,-1)])
    assert (m['net'],m['dd'],m['streak'],m['wins'])==(0,3,2,2)
    assert metrics([(1,-1),(2,-1)])['dd']==2
    assert metrics([])['streak']==0
test()
print(stamp(start),stamp(end))
book={m:{} for m in modes}
for sym in ['BTC_USDT','ETH_USDT']:
    b=validate([Bar(*x) for x in json.loads((out/(sym+'.json')).read_text())],'5m',end)
    assert len(b)==97*288 and b[0].t==start-7*86400 and b[-1].t==end-300
    data={'5m':b,'15m':group(b,3),'4h':group(b,48)}
    cache={TF[k]:engine.structure(v,TF[k]) for k,v in data.items()}
    for mode in modes:
        def choose(v,sec):
            changes,h=cache[sec]
            return ([e for e in changes if e['kind']==mode] if sec==300 and mode!='Combined' else changes),h
        with patch.object(engine,'structure',choose):
            rows=[r for r in engine.scan(data,'4h',s,end) if r['start']>=start]
        for r in rows:
            if 'signal' in r:
                assert mode=='Combined' or r['signal']['kind']==mode
                assert r['signal']['time']<=r['ready']<r['expires']
            r.update(exchange='MEXC',symbol=sym,id='MEXC-'+sym+'-v1-'+r['id'])
        enrich(rows,cfg['paper_costs'])
        for r in rows:
            if 'execution' not in r:continue
            old=book[mode].setdefault(r['execution'],r)
            assert old['status']==r['status'] and old['updated']==r['updated']
        print(sym,mode,len(rows),len(book[mode]),flush=True)
summary={}
with (out/'trades.csv').open('w',newline='') as f:
    w=csv.writer(f)
    w.writerow('strategy symbol trigger side fillUTC lastEventUTC entry stop target status grossR feesR slipR fundingR netR'.split())
    for mode,items in book.items():
        rows=sorted(items.values(),key=lambda r:(r['updated'],r['symbol'],r['execution']))
        for r in rows:
            w.writerow([mode,r['symbol'],r['signal']['kind'],r['side'],stamp(r['fill']),stamp(r['updated']),*[r['levels'][k] for k in ('entry','sl','tp')],r['status'],*[r.get(k,'') for k in ('R','feeR','slippageR','fundingR','netR')]])
        closed=[r for r in rows if 'netR' in r]
        m=metrics([(r['updated'],r['netR']) for r in closed])
        m.update(status=Counter(r['status'] for r in rows),gross=sum(r['R'] for r in closed),double=sum(2*r['netR']-r['R'] for r in closed),bySymbol={sym:sum(r['netR'] for r in closed if r['symbol']==sym) for sym in cfg['symbols']})
        summary[mode]=m
        print(mode,{k:v for k,v in m.items() if k!='curve'})
(out/'results.json').write_text(json.dumps(dict(start=start,end=end,settings=cfg,results=summary,hashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ['engine.py','costs.py','holdout.py']})))

