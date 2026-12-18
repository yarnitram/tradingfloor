"""Report-only scenarios. Never modify strategy IDs or persisted journal rows."""
from math import isfinite

def enrich(rows, assumptions):
    fee, slip, funding = (assumptions[k] for k in ('fee_bps','slippage_bps','funding_bps_8h'))
    if not all(type(x) in (float,int) and isfinite(x) for x in (fee,slip,funding)) or min(fee,slip)<0:
        raise ValueError('Invalid paper cost scenario')
    for r in rows:
        if 'fill' not in r: continue
        lv=r['levels']
        # Multiple CRT candles can point to the same strategy execution.
        r['execution']='|'.join(map(str,[r['exchange'],r['symbol'],r['id'].split('-')[2],r['frame'],r['side'],dict(r['events'])['Open'],lv['entry'],lv['sl'],lv['tp']]))
        if r['status'] not in ('TP','SL'): continue
        entry=lv['entry']
        exit_price=lv[r['status'].lower()]
        risk=abs(entry-lv['sl'])
        turnover=(entry+exit_price)/risk/10000
        duration=max(0,r['updated']-dict(r['events'])['Open'])
        r['feeR']=fee*turnover
        r['slippageR']=slip*turnover
        r['fundingR']=r['side']*funding*entry/risk/10000*duration/28800
        r['netR']=r['R']-r['feeR']-r['slippageR']-r['fundingR']

