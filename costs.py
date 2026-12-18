"""Report-only scenarios. Never modify strategy IDs or persisted journal rows."""
from math import isfinite

def rates(assumptions):
    fee, slip, funding = (assumptions[k] for k in ('fee_bps','slippage_bps','funding_bps_8h'))
    if not all(type(x) in (float,int) and isfinite(x) for x in (fee,slip,funding)) or min(fee,slip)<0:
        raise ValueError('Invalid paper cost scenario')
    return fee,slip,funding


def estimate(r, opened, assumptions):
    fee,slip,funding=rates(assumptions)
    lv=r['levels']
    entry=lv['entry']
    risk=abs(entry-lv['sl'])
    turnover=(entry+lv[r['status'].lower()])/risk/10000
    duration=max(0,r['updated']-opened)
    fee_r=fee*turnover
    slip_r=slip*turnover
    funding_r=r['side']*funding*entry/risk/10000*duration/28800
    return dict(feeR=fee_r,slippageR=slip_r,fundingR=funding_r,
                netR=r['R']-fee_r-slip_r-funding_r)


def enrich(rows, assumptions):
    rates(assumptions)
    for r in rows:
        if 'fill' not in r: continue
        lv=r['levels']
        # Multiple CRT candles can point to the same strategy execution.
        r['execution']='|'.join(map(str,[r['exchange'],r['symbol'],r['id'].split('-')[2],r['frame'],r['side'],dict(r['events'])['Open'],lv['entry'],lv['sl'],lv['tp']]))
        if r['status'] not in ('TP','SL'): continue
        r.update(estimate(r,dict(r['events'])['Open'],assumptions))
