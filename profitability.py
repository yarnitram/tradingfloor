"""Read-only R scenarios for the forward Market Watch journal."""
import json
from pathlib import Path
from math import fsum
from costs import estimate

ASSUMPTIONS=json.loads(Path(__file__).with_name('settings.json').read_text())['paper_costs']


def net_trade(t, assumptions=ASSUMPTIONS):
    if t['status'] not in ('TP','SL'):
        return None
    return estimate(t, t['fill'], assumptions)


def summarize(rows):
    if not rows:
        return dict(count=0,curve=[],net=None,drawdown=None)
    # Treat simultaneous closes as one equity change, independent of symbol order.
    closes={}
    for t,c in rows:
        closes.setdefault(t['updated'],[]).append(c['netR'])
    peak=worst=balance=0
    curve=[]
    for stamp, changes in sorted(closes.items()):
        balance+=fsum(changes)
        peak=max(balance,peak)
        worst=max(worst,peak-balance)
        curve.append([stamp,round(balance,5)])
    n=len(rows)
    values={k:round(fsum(c[k] for _,c in rows),6) for k in ('feeR','slippageR','fundingR')}
    # Bound the chart payload only. Risk statistics above use every close.
    if len(curve)>120:
        curve=[curve[round(i*(len(curve)-1)/119)] for i in range(120)]
    return dict(count=n,gross=round(fsum(t['R'] for t,_ in rows),6),
                net=round(balance,6),average=round(balance/n,6),
                drawdown=round(worst,6),positive=sum(c['netR']>0 for _,c in rows),
                curve=curve,**values)


def fill_key(t):
    lv=t['levels']
    return (t['symbol'],t['side'],t['fill'],lv['entry'],lv['sl'],lv['tp'])


def performance(rows, assumptions=ASSUMPTIONS):
    all_rows=[]
    unique={}
    for t in rows:
        costs=net_trade(t,assumptions)
        if costs is None:
            continue
        key=fill_key(t)
        pair=(t,costs)
        all_rows.append(pair)
        unique.setdefault(key,pair)
    return dict(assumptions=assumptions,setups=summarize(all_rows),
                fills=summarize(list(unique.values())))
