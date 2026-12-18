from feeds import mexc,TF,Bar
import json,time,csv
from pathlib import Path
out=Path('data/replay-20261217')
for sym in ['BTC_USDT','ETH_USDT']:
    bars=[Bar(*b) for b in json.loads((out/f'{sym}.json').read_text())]
    for tf in ['15m','4h']:
        n=TF[tf]//300
        native={}
        for i in range(4 if tf=='15m' else 1):
            for b in mexc(sym,tf,1797551999-i*900*TF[tf]):native[b.t]=b
            time.sleep(.3)
        bad=0
        for i in range(0,len(bars),n):
            v=bars[i:i+n]
            bad+=native[v[0].t]!=Bar(v[0].t,v[0].o,max(b.h for b in v),min(b.l for b in v),v[-1].c)
        print(sym,tf,len(bars)//n,bad)
rows=list(csv.DictReader((out/'fills.csv').open()))
assert len(rows)==79
for group in ['MSS','CHoCH','all']:
    a=[r for r in rows if group in ('all',r['trigger'])]
    print(group,len(a),sum(r['status']=='TP' for r in a),sum(float(r['netR']) for r in a))
    if group=='all':
        print('double costs',sum(2*float(r['netR'])-float(r['grossR']) for r in a))
        print([r for r in a if r['symbol']=='BTC_USDT' and '2026-11-24' in r['readyUTC']])
