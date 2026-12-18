"""Compare recorded CRT setups without altering strategy or alert state."""
import json
import math

from profitability import net_trade, summarize, fill_key


def parameters(query):
    if set(query)-{'atr','bias','zone'} or any(len(v)!=1 for v in query.values()):
        raise ValueError('Unknown or repeated filter')
    atr=float(query.get('atr',['0'])[0])
    bias=query.get('bias',['any'])[0]
    zone=query.get('zone',['any'])[0]
    if not math.isfinite(atr) or not 0<=atr<=10:
        raise ValueError('ATR must be between 0 and 10')
    if bias not in ('any','4h','15m','both') or zone not in ('any','FVG','iFVG','either'):
        raise ValueError('Invalid rule')
    return atr,bias,zone


def match(t, atr, bias, zone):
    frames={'any':(), 'both':('4h','15m')}.get(bias,(bias,))
    tags=t.get('bias') or {}
    zones=t.get('zones')
    ratio=t.get('atr')
    if atr and (not isinstance(ratio,(float,int)) or not math.isfinite(ratio)):
        return None
    if any(tags.get(f) not in ('Bullish','Bearish','Neutral') for f in frames):
        return None
    if zone!='any' and not isinstance(zones,dict):
        return None
    expected='Bullish' if t['side']==1 else 'Bearish'
    return ((not atr or ratio>=atr) and all(tags[f]==expected for f in frames)
            and (zone=='any' or (zone=='either' and bool({'FVG','iFVG'} & zones.keys())) or zone in zones))


def metrics(rows):
    unique={}
    for t,c in rows:
        if c is not None:
            unique.setdefault(fill_key(t),(t,c))
    resolved=list(unique.values())
    stats=summarize(resolved)
    n=len(resolved)
    wins=sum(t['status']=='TP' for t,_ in resolved)
    return dict(setups=len(rows),closed=n,wins=wins,rate=round(100*wins/n,2) if n else None,
                net=stats['net'],average=stats.get('average'),drawdown=stats['drawdown'])


def compare(db, cohort, query):
    trades=(json.loads(row[0]) for row in db.execute(
        'SELECT body FROM paper WHERE k=? ORDER BY symbol,setup',(cohort,)))
    return compare_rows(trades,query)


def compare_rows(trades,query):
    custom=parameters(query)
    rows=[(t,net_trade(t)) for t in trades]
    presets=[('Custom',*custom),('Body ≥ 1× ATR',1,'any','any'),('Body ≥ 1.5× ATR',1.5,'any','any'),
             ('Body ≥ 2× ATR',2,'any','any'),('4H aligned',0,'4h','any'),
             ('15m aligned',0,'15m','any'),('Both aligned',0,'both','any'),
             ('15m FVG',0,'any','FVG'),('15m iFVG',0,'any','iFVG')]
    result=[]
    for label,atr,bias,zone in presets:
        eligible=[]
        selected=[]
        for pair in rows:
            keep=match(pair[0],atr,bias,zone)
            if keep is not None:
                eligible.append(pair)
                if keep:
                    selected.append(pair)
        result.append(dict(label=label,missing=len(rows)-len(eligible),
                           baseline=metrics(eligible),selected=metrics(selected)))
    return dict(all=metrics(rows),rules=result)
