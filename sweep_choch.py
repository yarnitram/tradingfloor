"""Separate paper-only Point A sweep and swing-break strategy.

All decisions use closed 5m bars. A higher-timeframe swing becomes visible
only after five candles to its right have closed. No order or alert APIs.
"""
from decimal import Decimal

from engine import Bar, TF

FRAMES=('1h','2h','4h')
WIDTH=5
WAIT=24*3600
FIB=Decimal('0.382')
REWARD=Decimal('2.85')


def closed_higher(five, frame, source_step=300):
    step=TF[frame]
    count=step//source_step
    groups={}
    for bar in five:
        groups.setdefault(bar.t//step*step,[]).append(bar)
    out=[]
    for start,group in sorted(groups.items()):
        if (len(group)==count and group[0].t==start and
                group[-1].t+source_step==start+step and
                all(b.t+source_step==group[i+1].t for i,b in enumerate(group[:-1]))):
            out.append(Bar(start,group[0].o,max(b.h for b in group),
                           min(b.l for b in group),group[-1].c))
    return out


def swings(bars,step):
    found=[]
    for i in range(WIDTH,len(bars)-WIDTH):
        window=bars[i-WIDTH:i+WIDTH+1]
        bar=bars[i]
        reveal=bars[i+WIDTH].t+step
        if all(bar.h>x.h for x in window if x is not bar):
            found.append((reveal,-1,bar.t,bar.h))
        if all(bar.l<x.l for x in window if x is not bar):
            found.append((reveal,1,bar.t,bar.l))
    return sorted(found)


def price_tick(five):
    places=max((min(8,max(0,-Decimal(str(value)).as_tuple().exponent))
                for bar in five[-200:] for value in (bar.o,bar.h,bar.l,bar.c)),default=4)
    return Decimal(1).scaleb(-places)


def plan(point_a,broken,side,tick):
    a=Decimal(str(point_a))
    b=Decimal(str(broken))
    entry=b-FIB*(b-a) if side==1 else b+FIB*(a-b)
    stop=a-tick if side==1 else a+tick
    entry=entry.quantize(tick)
    target=(entry+Decimal(side)*REWARD*abs(entry-stop)).quantize(tick)
    if not (stop>0 and side*(target-entry)>0 and side*(entry-stop)>0):
        raise ValueError('Invalid sweep plan')
    return dict(entry=float(entry),sl=float(stop),tp=float(target))


def scan_frame(five,frame,now,higher=None):
    step=TF[frame]
    bars=[b for b in five if b.t+300<=now]
    context=[b for b in higher if b.t+step<=now] if higher is not None else closed_higher(bars,frame)
    pivots=swings(context,step)
    latest={1:None,-1:None}
    active={1:None,-1:None}
    used=set()
    output=[]
    cursor=0
    for index,bar in enumerate(bars):
        while cursor<len(pivots) and pivots[cursor][0]<=bar.t:
            _,side,stamp,level=pivots[cursor]
            latest[side]=(stamp,level)
            cursor+=1
        for side in (1,-1):
            candidate=active[side]
            if candidate is None:
                old=latest[side]
                opposite=latest[-side]
                if old is None or opposite is None:
                    continue
                key=(side,old[0])
                crossed=(bar.l<old[1] if side==1 else bar.h>old[1])
                if not crossed or key in used:
                    continue
                used.add(key)
                active[side]=dict(start=bar.t,pivot=old,broken=opposite,
                                  point_a=bar.l if side==1 else bar.h,point_a_time=bar.t)
                continue
            if bar.t-candidate['start']>=WAIT:
                active[side]=None
                continue
            extreme=bar.l if side==1 else bar.h
            extended=side*(extreme-candidate['point_a'])<0
            if extended:
                candidate['point_a']=extreme
                candidate['point_a_time']=bar.t
            broken=candidate['broken'][1]
            crossed=bar.h>broken if side==1 else bar.l<broken
            if not crossed:
                continue
            active[side]=None
            # The order of a new Point A and CHoCH in one 5m candle is unknown.
            if extended or side*(broken-candidate['point_a'])<=0:
                continue
            try:
                levels=plan(candidate['point_a'],broken,side,price_tick(bars[max(0,index-199):index+1]))
            except ValueError:
                continue
            ready=bar.t+300
            output.append(dict(id=f"sweep-{frame}-{candidate['pivot'][0]}-{side}",
                               frame=frame,side=side,start=candidate['start'],
                               ready=ready,expires=ready+WAIT,levels=levels,
                               signal=dict(kind='CHoCH',point_a=candidate['point_a'],
                                           point_a_time=candidate['point_a_time'],
                                           old=candidate['pivot'][1],old_time=candidate['pivot'][0],
                                           broken=broken,broken_time=candidate['broken'][0],
                                           choch_time=bar.t,
                                           break_type='wick-or-close'),
                               status='Ready',updated=ready))
    return output


def scan(five,now,higher=None):
    higher=higher or {}
    one=closed_higher([b for b in higher.get('1h',[]) if b.t+TF['1h']<=now],
                      '2h',TF['1h']) if higher.get('1h') else None
    sources={'1h':higher.get('1h'),'2h':one,'4h':higher.get('4h')}
    return [row for frame in FRAMES for row in scan_frame(five,frame,now,sources[frame])]
