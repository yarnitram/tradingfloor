"""All timestamps are UTC seconds. Bars labelled by OPEN time."""
from typing import NamedTuple
from bisect import bisect_left
from math import log, exp

class Bar(NamedTuple):
    t:int
    o:float
    h:float
    l:float
    c:float

TF={'1m':60,'3m':180,'5m':300,'15m':900,'30m':1800,'1h':3600,'2h':7200,'4h':14400,'1d':86400,'1w':604800}
PROFILES={'1h':('5m','1m'),'4h':('15m','5m'),'1d':('1h','15m'),'1w':('4h','1h')}

def structure(bars,sec,n=3):
    # Only make a pivot visible after all right-hand bars have closed.
    highs, lows, events, history = [],[],[],[]
    used=set()
    prices_h=[b.h for b in bars]
    prices_l=[b.l for b in bars]
    trend=0
    direction=0
    protected=None
    for i,b in enumerate(bars):
        if i>=2*n:
            j=i-n
            p=bars[j]
            # Strict pivots. Reject most non-pivots before slicing either window.
            high=p.h>prices_h[j-1] and p.h>prices_h[j+1] and p.h>max(prices_h[j-n:j]) and p.h>max(prices_h[j+1:i+1])
            low=p.l<prices_l[j-1] and p.l<prices_l[j+1] and p.l<min(prices_l[j-n:j]) and p.l<min(prices_l[j+1:i+1])
            if high: highs.append((p.t,p.h))
            if low: lows.append((p.t,p.l))
            if (high or low) and len(highs)>=2 and len(lows)>=2:
                dh=highs[-1][1]-highs[-2][1]
                dl=lows[-1][1]-lows[-2][1]
                trend=1 if dh>0 and dl>0 else -1 if dh<0 and dl<0 else 0
        if not highs or not lows: continue
        end=b.t+sec
        for side,levels,origins in [(1,highs,lows),(-1,lows,highs)]:
            key,level=protected if direction==-side and protected else levels[-1]
            price=b.c if sec<=900 else (b.h if side==1 else b.l)
            if (side,key) in used or side*(price-level)<=0: continue
            used.add((side,key))
            origin=origins[-1]
            wick=b.h if side==1 else b.l
            if direction!=side and side*(wick-origin[1])>0:
                events.append(dict(time=end,side=side,origin=origin[1],wick=wick,broken=level,
                                   kind='MSS' if abs(b.c-b.o)>.6*(b.h-b.l) else 'CHoCH'))
            direction,protected=side,origin
            break
        intact=protected and direction*(b.c-protected[1])>0
        bias=direction if trend==direction and intact else 0
        history.append((end,{1:'Bullish',-1:'Bearish',0:'Neutral'}[bias]))
    return events,history

def external_structure(bars,sec,n=3):
    """Closed-body reversals through a protected HH/HL or LH/LL swing.

    A three-bar pivot is only known after its right-hand bars close. Smaller
    pivots inside the current external leg cannot replace its protected level.
    """
    highs,lows,events=[],[],[]
    prices_h=[b.h for b in bars]
    prices_l=[b.l for b in bars]
    direction=blocked=0
    protected=origin=None
    for i,b in enumerate(bars):
        if i>=2*n:
            j=i-n
            p=bars[j]
            if p.h>max(prices_h[j-n:j]) and p.h>max(prices_h[j+1:i+1]):
                highs.append((p.t,p.h))
            if p.l<min(prices_l[j-n:j]) and p.l<min(prices_l[j+1:i+1]):
                lows.append((p.t,p.l))
        trend=0
        if len(highs)>=2 and len(lows)>=2:
            dh=highs[-1][1]-highs[-2][1]
            dl=lows[-1][1]-lows[-2][1]
            trend=1 if dh>0 and dl>0 else -1 if dh<0 and dl<0 else 0
        if not direction and trend and trend!=blocked:
            direction=trend
            protected=lows[-1] if trend==1 else highs[-1]
            origin=highs[-1] if trend==1 else lows[-1]
        elif direction and trend==direction:
            candidate=lows[-1] if direction==1 else highs[-1]
            if (candidate[0]>protected[0] and
                    direction*(candidate[1]-protected[1])>0):
                protected=candidate
                origin=highs[-1] if direction==1 else lows[-1]
        if not direction:
            continue
        side=-direction
        if side*(b.c-protected[1])<=0:
            continue
        wick=b.h if side==1 else b.l
        if side*(wick-origin[1])<=0:
            continue
        events.append(dict(time=b.t+sec,side=side,origin=origin[1],wick=wick,
                           broken=protected[1],protected_time=protected[0],
                           structure='external',
                           kind='MSS' if abs(b.c-b.o)>.6*(b.h-b.l) else 'CHoCH'))
        blocked,direction=direction,0
        protected=origin=None
    return events

def gaps(bars,side):
    out={}
    for i in range(2,len(bars)):
        a,b=bars[i-2],bars[i]
        if b.l>a.h: d,lo,hi=1,a.h,b.l
        elif b.h<a.l: d,lo,hi=-1,b.h,a.l
        else: continue
        flip=False
        for x in bars[i+1:]:
            if (x.c<lo if d==1 else x.c>hi):
                if flip: break
                d,flip=-d,True
        else:
            if d==side: out['iFVG' if flip else 'FVG']=[lo,hi]
    return out

def levels(origin,wick,cfg):
    if cfg.get('log_fib') and origin>0 and wick>0:
        return {k:round(exp(log(wick)+(log(origin)-log(wick))*cfg[k]),12)
                for k in ('entry','sl','tp')}
    return {k:round(wick+(origin-wick)*cfg[k],12) for k in ('entry','sl','tp')}

def hit(b,price,d):
    return b.l<=price if d==1 else b.h>=price

def opposite_sweep(b, limits, side):
    """The unswept side of C1 was taken before an entry filled."""
    return b.h>limits[1] if side==1 else b.l<limits[0]

def reference_scores(bars, *, body=False, frame='4h'):
    """Index C1 body or range / prior Wilder ATR(14) by C2 open time."""
    step=TF[frame]
    prev=atr=None
    seed=[]
    scores={}
    for c in bars:
        if prev is None or c.t!=prev.t+step:
            prev,atr,seed=c,None,[]
            continue
        if atr is not None and atr>0:
            scores[c.t+step]=(abs(c.c-c.o) if body else c.h-c.l)/atr
        tr=max(c.h,prev.c)-min(c.l,prev.c)
        if atr is None:
            seed.append(tr)
            if len(seed)==14:atr=sum(seed)/14
        else:
            atr+=(tr-atr)/14
        prev=c
    return scores

def atr_limit(cfg):
    v=cfg.get('min_reference_atr',0)
    if type(v) not in (float,int) or not 0<=v<float('inf'):
        raise ValueError('Invalid minimum reference ATR')
    if v and cfg['profiles'] not in (['4h'],['1d']):
        raise ValueError('Reference ATR requires one supported CRT profile')
    return v


def line_confluence(bars, snap, entry, side, width=3):
    """Confirmed swings on the 4H close line, visible at snap only."""
    closed=[b for b in bars if b.t+TF['4h']<=snap][-120:]
    result={'support':None,'resistance':None,'trendline':None}
    if len(closed)<16: return result
    highs=[]; lows=[]
    for i in range(width,len(closed)-width):
        p=closed[i].c
        if all(p>closed[j].c for j in range(i-width,i+width+1) if j!=i): highs.append((closed[i].t,p))
        if all(p<closed[j].c for j in range(i-width,i+width+1) if j!=i): lows.append((closed[i].t,p))
    tr=[max(b.h,closed[i-1].c)-min(b.l,closed[i-1].c) for i,b in enumerate(closed) if i]
    atr=sum(tr[:14])/14
    for value in tr[14:]: atr+=(value-atr)/14
    if atr<=0: return result
    support=max((p for _,p in lows if p<=entry),default=None)
    resistance=min((p for _,p in highs if p>=entry),default=None)
    if support is not None: result['support']={'price':support,'distance_atr':(entry-support)/atr}
    if resistance is not None: result['resistance']={'price':resistance,'distance_atr':(resistance-entry)/atr}
    anchors=lows if side==1 else highs
    if len(anchors)>=2:
        (t0,p0),(t1,p1)=anchors[-2:]
        slope=(p1-p0)/(t1-t0)
        projected=p1+slope*(snap-t1)
        result['trendline']={'price':projected,'distance_atr':abs(entry-projected)/atr,
                             'aligned':slope*side>0,
                             'supporting':side*(entry-projected)>=0,
                             'anchors':[[t0,p0],[t1,p1]]}
    return result

def scan(data,frame,cfg,now):
    mid,small=PROFILES[frame]
    sec=TF[small]
    big=data[frame]
    minimum=max(1.0,atr_limit(cfg)) if frame in ('4h','1d') else atr_limit(cfg)
    scores=reference_scores(big,body=True,frame=frame) if minimum else {}
    bars=[x for x in data[small] if x.t+sec<=now]
    changes,small_history=structure(bars,sec)
    if frame in ('4h','1d') and cfg.get('external_structure'):
        changes=external_structure(bars,sec)
    histories={k:small_history if k==small else structure(
        [x for x in v if x.t+TF[k]<=now],TF[k])[1] for k,v in data.items() if k!='3m'}
    stamps=[x.t for x in data[small]]
    higher={x.t:x for x in big}
    results=[]
    for ref,b in zip(big,big[1:]):
        if b.t>now: continue
        if ref.o==ref.c: continue
        if minimum and scores.get(b.t,0)<minimum: continue
        end=b.t+TF[frame]
        # Closed history is sorted. No sweep is possible without the first small bar.
        if not stamps or b.t<stamps[0]: continue
        segment=data[small][bisect_left(stamps,b.t):bisect_left(stamps,min(end,now))]
        if not segment or segment[0].t!=b.t: continue
        sides=[d for d in (1,-1) if (b.l<ref.l if d==1 else b.h>ref.h)]
        for d in sides:
            swept=next((min(now,x.t+sec) for x in segment if (x.l<ref.l if d==1 else x.h>ref.h)),None)
            if not swept: continue
            validated=end+TF[frame]
            entry_expires=validated+cfg['hours']*3600
            signal_deadline=min(entry_expires,validated+TF['4h']) if frame=='4h' else entry_expires
            r=dict(id=f'{frame}-{b.t}-{d}',frame=frame,mid=mid,small=small,side=d,
                   start=b.t,close=end,validated=validated,
                   expires=signal_deadline,range=[ref.l,ref.h],events=[])
            results.append(r)
            def mark(state,t):
                r.update(status=state,updated=t)
                r['events'].append([state,t])
            mark('Potential',swept)
            if now<end or segment[-1].t+sec!=end: continue
            if len(sides)>1:
                mark('Two-sided',end)
                continue
            c3=higher.get(end)
            if c3 is None or now<validated:
                continue
            c2_returned=min(ref.o,ref.c)<b.c<max(ref.o,ref.c)
            c3_broke_c2_sweep=(c3.l<b.l if d==1 else c3.h>b.h)
            if (not min(ref.o,ref.c)<c3.c<max(ref.o,ref.c) or
                    opposite_sweep(c3,r['range'],d) or
                    (c2_returned and c3_broke_c2_sweep)):
                mark('Failed CRT',validated)
                continue
            mark('Confirmed',validated)
            post=[x for x in bars if end<=x.t<entry_expires]
            opposite=next((x.t+sec for x in post if opposite_sweep(x,r['range'],d)),None)
            # Once C3 has confirmed, a completed candle on the CRT timeframe
            # closing beyond the swept C1 edge ends the pending setup.
            same_side_close=next((x.t+TF[frame] for x in big
                                  if validated<=x.t and x.t+TF[frame]<=min(now,entry_expires)
                                  and (x.c<ref.l if d==1 else x.c>ref.h)),None)
            invalidated=min((t for t in (opposite,same_side_close)
                             if t is not None),default=None)
            for e in changes:
                t=e['time']
                if e['side']!=d or t<swept or t>signal_deadline: continue
                if cfg.get('entry_kinds') and e['kind'] not in cfg['entry_kinds']: continue
                if invalidated is not None and t>=invalidated: break
                lv=levels(e['origin'],e['wick'],cfg)
                if frame in ('4h','1d') and cfg.get('tp2_boundary'):
                    lv['tp2']=ref.h if d==1 else ref.l
                ready=max(t,validated)
                if any(hit(x,lv['entry'],d) for x in bars if t<=x.t and x.t+sec<=ready):
                    r.setdefault('missed',[]).append(t)
                    continue
                r.update(levels=lv,signal=e,early=t<validated,ready=ready)
                r['expires']=entry_expires
                mark('Ready',ready)
                break
            snap=r.get('ready',validated)
            r['bias']={k:next((v for t,v in reversed(h) if t<=snap),'Neutral') for k,h in histories.items()}
            r['zones']=gaps([x for x in data[mid] if x.t+TF[mid]<=snap][-60:],d)
            if 'levels' in r and frame=='4h':
                r['confluence_4h']=line_confluence(big,snap,lv['entry'],d)
            if 'levels' in r:
                for x in data[small]:
                    if x.t<ready or x.t>=now: continue
                    if 'fill' not in r:
                        if x.t>=r['expires']: break
                        if invalidated is not None and x.t+sec>=invalidated:
                            mark('Failed CRT',invalidated)
                            break
                        if x.t+sec<=now and opposite_sweep(x,r['range'],d):
                            mark('Failed CRT',x.t+sec)
                            break
                        if not hit(x,lv['entry'],d): continue
                        r['fill']=min(now,x.t+sec)
                        mark('Open',x.t+sec)
                    if x.t+sec>now: break
                    stop=hit(x,lv['sl'],d)
                    win=hit(x,lv['tp'],-d)
                    if stop or win:
                        if win and (stop or r['fill']==x.t+sec):
                            mark('Ambiguous',x.t+sec)
                        else:
                            mark('SL' if stop else 'TP',x.t+sec)
                            r['R']=-1 if stop else abs((lv['tp']-lv['entry'])/(lv['sl']-lv['entry']))
                        break
            if (invalidated is not None and 'fill' not in r and r['status']!='Failed CRT'
                    and ('levels' in r or invalidated<=signal_deadline) and now>=invalidated):
                mark('Failed CRT',invalidated)
            if r['status'] not in ('Failed CRT',) and 'fill' not in r and now>=r['expires']:
                mark('Expired',r['expires'])
    return results

