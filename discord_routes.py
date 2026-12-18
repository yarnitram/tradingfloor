"""Route by stored C1 range / prior ATR. Keep webhook secrets out of delivery rows."""
from hashlib import sha256
from math import isfinite
import os

DEFAULT='TFMARKET_DISCORD_WEBHOOK'
CRT='TFMARKET_CRT_WEBHOOK'
RESULTS='TFMARKET_RESULTS_WEBHOOK'
STAGES=('Confirmed','Ready','Open')
OUTCOMES=('TP','SL','Expired')


def large(t):
    value=t.get('atr')
    return type(value) in (float,int) and isfinite(value) and value>=2


def target(t):
    status=t.get('status')
    if status in OUTCOMES:
        return RESULTS
    if status in STAGES and large(t):
        return CRT
    return DEFAULT


def routes(cohort):
    scopes={}
    for key in (DEFAULT,CRT,RESULTS):
        url=os.getenv(key)
        if not url:
            continue
        prefix=cohort+'/'+sha256(url.encode()).hexdigest()
        if key==CRT:
            # One row per milestone even if the first entry is ready at confirmation.
            for stage in STAGES:
                scopes[stage]=prefix+'/'+stage
        else:
            scopes[key]=prefix
    return scopes


def scope_for(t,scopes):
    key=target(t)
    if key==CRT:
        key=t['status']
    return scopes.get(key) or scopes.get(DEFAULT)


def milestones(signals,ratios,now):
    pending=[]
    for s in signals:
        if 'Confirmed' not in dict(s['events']):
            continue
        details=dict(id=s['id'],side=s['side'],range=s['range'],atr=ratios.get(s['start']))
        if large(details) and now-600<=s['close']<=now:
            pending.append(dict(details,status='Confirmed',updated=s['close']))
        if s['status']=='Expired' and 'levels' not in s and now-600<=s['expires']<=now:
            pending.append(dict(details,status='Expired',updated=s['expires']))
    return pending


def events(db,cohort,symbol,pending,changes):
    for t in pending:
        if t['status']=='Expired' and db.execute(
            'SELECT 1 FROM paper WHERE k=? AND symbol=? AND setup=?',
            (cohort,symbol,t['id'])).fetchone():
            continue
        yield dict(t,symbol=symbol)
    yield from changes
