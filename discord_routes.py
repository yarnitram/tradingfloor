"""Route by stored C1 body / prior ATR. Keep webhook secrets out of delivery rows."""
from hashlib import sha256
from math import isfinite
import os

DEFAULT='TFMARKET_DISCORD_WEBHOOK'
CRT='TFMARKET_CRT_WEBHOOK'
RESULTS='TFMARKET_RESULTS_WEBHOOK'
WATCH='TFMARKET_WATCH_WEBHOOK'
STAGES=('Confirmed','Ready','Open')
WATCH_STAGES=('Reference','Swept')
OUTCOMES=('TP','SL','Expired')


def large(t):
    value=t.get('atr')
    return type(value) in (float,int) and isfinite(value) and value>=2


def target(t):
    status=t.get('status')
    if status in ('Ready','Open'):
        ratio=t.get('atr')
        if type(ratio) not in (float,int) or not isfinite(ratio) or ratio<1:
            return None
    if status in OUTCOMES:
        return RESULTS
    if status in WATCH_STAGES:
        return WATCH
    if status in STAGES and large(t):
        return CRT
    return DEFAULT


def routes(cohort):
    scopes={}
    for key in (DEFAULT,CRT,RESULTS,WATCH):
        url=os.getenv(key)
        if not url:
            continue
        prefix=cohort+'/'+sha256(url.encode()).hexdigest()
        if key in (CRT,WATCH):
            # One row per milestone even if the first entry is ready at confirmation.
            for stage in STAGES if key==CRT else WATCH_STAGES:
                scopes[stage]=prefix+'/'+stage
        else:
            scopes[key]=prefix
    return scopes


def scope_for(t,scopes):
    key=target(t)
    if key is None:
        return None
    if key in (CRT,WATCH):
        key=t['status']
    return scopes.get(key) or scopes.get(DEFAULT)


def watch_events(ref,current,ratio,signals,five,now,since=0):
    """Reference close and first sweep, each emitted only near its event time."""
    pending=[]
    if current<since or ratio is None or not isfinite(ratio) or ratio<1 or ref.o==ref.c:
        return pending
    if current>=since and now-600<=current<=now:
        pending.append(dict(id=f'4h-{current}-0',side=0,range=[ref.l,ref.h],atr=ratio,
                            status='Reference',updated=current))
    by_end={b.t+300:b for b in five}
    for s in signals:
        swept=dict(s['events']).get('Potential')
        if swept is None or s['start']!=current or not now-600<=swept<=now:
            continue
        bar=by_end.get(swept)
        price=(bar.l if s['side']==1 else bar.h) if bar else None
        event=dict(id=s['id'],side=s['side'],range=s['range'],atr=ratio,
                   status='Swept',updated=swept)
        if price is not None: event['_sweep']=price
        pending.append(event)
    return pending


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
