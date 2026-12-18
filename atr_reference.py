"""Offline CRT reference selection. No changes to engine or live settings."""
from engine import Bar,scan
from feeds import validate
from costs import enrich
from pathlib import Path
import csv,json,math
def ratios(bars,n=14):
    # Key by C2 open. C1 is the immediately preceding closed range candle.
    result={}
    atr=None
    seed=[]
    for prev,c in zip(bars,bars[1:]):
        if c.t-prev.t!=14400:raise ValueError('Non-contiguous 4h history')
        if atr is not None and atr>0:result[c.t+14400]=(c.h-c.l)/atr
        tr=max(c.h,prev.c)-min(c.l,prev.c)
        if atr is None:
            seed.append(tr)
            if len(seed)==n:atr=sum(seed)/n
        else:atr+=(tr-atr)/n
    return result
def group(b,n):
    assert len(b)%n==0
    return [Bar(v[0].t,v[0].o,max(x.h for x in v),min(x.l for x in v),v[-1].c) for i in range(0,len(b),n) if (v:=b[i:i+n])]
def run():
    out=Path('data/atr-reference')
    out.mkdir(exist_ok=True)
    settings=json.loads(Path('settings.json').read_text())
    cfg=settings['strategies'][0]
    results=[]
    for folder,days,expected,base in [('filters-20260805',180,474,-102.44),('holdout-20261110',90,213,-4.05),('replay-20261217',30,79,23.00)]:
        picks={k:{} for k in [0,1,1.25,1.5,2]}
        for sym in settings['symbols']:
            src=Path('data')/folder
            raw=json.loads((src/(sym+'.json')).read_text())
            end=raw[-1][0]+300
            b=validate([Bar(*x) for x in raw],'5m',end)
            assert len(b)==(days+7)*288
            data={'5m':b,'15m':group(b,3),'4h':group(b,48)}
            scores=ratios(data['4h'])
            if days==180:
                rows=json.loads((src/f'{sym}-Combined.json').read_text())
            else:
                rows=[r for r in scan(data,'4h',cfg,end) if r['start']>=end-days*86400 and 'fill' in r]
                for r in rows:r.update(exchange='MEXC',symbol=sym,id='MEXC-'+sym+'-v1-'+r['id'])
            enrich(rows,settings['paper_costs'])
            for r in rows:
                if 'netR' not in r:continue
                c=data['4h'][(r['start']-b[0].t)//14400-1]
                assert [c.l,c.h]==r['range']
                score=scores[r['start']]
                for k,a in picks.items():
                    if score>=k:a.setdefault(r['execution'],r)
        for k,a in picks.items():
            v=list(a.values())
            net=sum(r['netR'] for r in v)
            wins=sum(r['netR']>0 for r in v)
            if k==0:assert len(v)==expected and abs(net-base)<.01
            result=[days,k,len(v),wins,round(100*wins/len(v),2) if v else '',round(net,3),round(net/len(v),4) if v else '',round(sum(2*r['netR']-r['R'] for r in v),3)]
            print(result,flush=True)
            results.append(result)
    with (out/'summary.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow('days minATR closed netWins winPct netR avgR doubleCostR'.split())
        w.writerows(results)
if __name__=='__main__':run()
