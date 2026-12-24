"""Separate daily CRT paper setup using closed C3 and 15M structure breaks."""
from engine import TF, reference_scores, scan
import discord_routes as routing
import fresh_start


CONFIG=dict(name='Daily CRT',engine='crt',profiles=['1d'],entry=.382,
            sl=1.05,tp=-2,hours=48,min_reference_atr=1,
            log_fib=True,tp2_boundary=True)
ACTIVE=('Ready','Open','Confirmed')


def analyze(data,now,since=0):
    day=TF['1d']
    daily=[b for b in data.get('1d',[]) if b.t+day<=now][-80:]
    if len(daily)<17 or not data.get('15m'):
        return dict(error='Daily history warming up',active=[]),[],[]
    scores=reference_scores(daily,body=True,frame='1d')
    signals=[s for s in scan({'1d':daily,'1h':data.get('1h',[]),
                              '15m':data['15m']},'1d',
                             dict(CONFIG,external_structure=True),now)
             if fresh_start.eligible(s,since)]
    active=[]
    for s in signals:
        if s['status'] not in ACTIVE:
            continue
        row={k:s[k] for k in ('id','start','side','status','levels','ready','expires',
                               'signal','range','bias','zones','fill') if k in s}
        row.update(frame='1d',atr=scores.get(s['start']),zone_data=len(data.get('1h',[]))>=3)
        active.append(row)
    active.sort(key=lambda x:(ACTIVE.index(x['status']),-x['start']))
    candidates=[dict({k:s[k] for k in ('id','side','levels','ready','expires',
                                        'range','signal','bias','zones') if k in s},
                     frame='1d',atr=scores.get(s['start']),atr_basis='body-v1')
                for s in signals if 'levels' in s and s['status']!='Failed CRT'
                and s['levels']['entry']!=s['levels']['sl']]
    events=[dict(e,frame='1d') for e in routing.milestones(signals,scores,now,threshold=1)]
    current=now//day*day
    ref=next((b for b in reversed(daily) if b.t==current-day),None)
    tail=[b for b in data['15m'] if current<=b.t and b.t+TF['15m']<=now]
    return dict(period=current,lo=ref.l if ref else None,
                hi=ref.h if ref else None,atr=scores.get(current),
                low=min((b.l for b in tail),default=None),
                high=max((b.h for b in tail),default=None),active=active),candidates,events
