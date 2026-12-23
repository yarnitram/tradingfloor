"""Route by stored C1 body / prior ATR. Keep webhook secrets out of delivery rows."""
from hashlib import sha256
from math import isfinite
import os

DEFAULT='TFMARKET_DISCORD_WEBHOOK'
CRT='TFMARKET_CRT_WEBHOOK'
RESULTS='TFMARKET_RESULTS_WEBHOOK'
WATCH='TFMARKET_WATCH_WEBHOOK'
DARK='TFMARKET_DARK_WEBHOOK'
DARK_JOURNAL='TFMARKET_DARK_JOURNAL_WEBHOOK'
LTF_DARK='TFMARKET_LTF_DARK_WEBHOOK'
STAGES=('Confirmed','Ready','Open')
WATCH_STAGES=('Reference','Swept')
OUTCOMES=('TP','TP2 hit','SL','Expired','Failed CRT')


def large(t):
    value=t.get('atr')
    return type(value) in (float,int) and isfinite(value) and value>=2


def target(t):
    status=t.get('status')
    if t.get('strategy')=='ltf_dark_system':
        return LTF_DARK if status in ('Ready','Open','TP','SL','Expired','Ambiguous','Gap') else None
    if t.get('strategy')=='dark_system':
        return DARK_JOURNAL if status in ('TP','SL','Expired','Ambiguous','Gap') else DARK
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
    for key in (DEFAULT,CRT,RESULTS,WATCH,DARK,DARK_JOURNAL,LTF_DARK):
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
    if t.get('strategy') in ('dark_system','ltf_dark_system'):
        return scopes.get(key)
    if key in (CRT,WATCH):
        key=t['status']
    return scopes.get(key) or scopes.get(DEFAULT)


def watch_events(ref,current,ratio,signals,five,now,since=0):
    """Reference close and first closed 5m return into C1 body after a sweep."""
    pending=[]
    if current<since or ratio is None or not isfinite(ratio) or ratio<1 or ref.o==ref.c:
        return pending
    if current>=since and now-600<=current<=now:
        pending.append(dict(id=f'4h-{current}-0',side=0,range=[ref.l,ref.h],atr=ratio,
                            status='Reference',updated=current))
    body_low,body_high=sorted((ref.o,ref.c))
    for s in signals:
        swept=dict(s['events']).get('Potential')
        if swept is None or s['start']!=current:
            continue
        c2=[b for b in five if current<=b.t<current+14400 and b.t+300<=now]
        returned=next((b for b in c2 if b.t+300>=swept and body_low<b.c<body_high),None)
        if returned is None or not now-600<=returned.t+300<=now:
            continue
        through=[b for b in c2 if b.t<=returned.t]
        price=(min(b.l for b in through) if s['side']==1 else max(b.h for b in through))
        event=dict(id=s['id'],side=s['side'],range=s['range'],atr=ratio,
                   status='Swept',updated=returned.t+300,body=[body_low,body_high],
                   _sweep=price,_return=returned.c)
        pending.append(event)
    return pending


def milestones(signals,ratios,now,threshold=2):
    pending=[]
    for s in signals:
        events=dict(s['events'])
        if 'Confirmed' not in events:
            continue
        details=dict(id=s['id'],side=s['side'],range=s['range'],atr=ratios.get(s['start']))
        confirmed=events['Confirmed']
        if details['atr'] is not None and isfinite(details['atr']) and details['atr']>=threshold and now-600<=confirmed<=now:
            pending.append(dict(details,status='Confirmed',updated=confirmed))
        if s['status'] in ('Expired','Failed CRT') and 'levels' not in s:
            stamp=s['expires'] if s['status']=='Expired' else s['updated']
            if now-600<=stamp<=now:
                pending.append(dict(details,status=s['status'],updated=stamp))
    return pending


def events(db,cohort,symbol,pending,changes):
    for t in pending:
        if t['status']=='Expired' and db.execute(
            'SELECT 1 FROM paper WHERE k=? AND symbol=? AND setup=?',
            (cohort,symbol,t['id'])).fetchone():
            continue
        yield dict(t,symbol=symbol)
    yield from changes
