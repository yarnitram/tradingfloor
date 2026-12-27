"""Paper-only BOS, opposite-swing CHoCH and 0.382 retracement strategy.

Each setup uses closed candles from its own timeframe. A swing becomes visible
only after three candles to its right have closed. No order or alert APIs.
"""
from decimal import Decimal

from engine import Bar, TF

FRAMES=('1h','2h','4h')
WIDTH=3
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


def protected_swing(opposites, side, after, before=None):
    """The outermost opposite swing in one external structure leg."""
    leg=[pivot for pivot in opposites if pivot[0]>after and
         (before is None or pivot[0]<before)]
    if not leg:
        return None
    return (min(leg,key=lambda pivot:(pivot[1],pivot[0])) if side==-1 else
            max(leg,key=lambda pivot:(pivot[1],-pivot[0])))


def scan_frame(five,frame,now,higher=None,break_mode='wick-or-close'):
    step=TF[frame]
    context=[b for b in higher if b.t+step<=now] if higher is not None else closed_higher(
        [b for b in five if b.t+300<=now],frame)
    pivots=swings(context,step)
    latest={1:None,-1:None}
    previous={1:None,-1:None}
    visible={1:[],-1:[]}
    active={1:None,-1:None}
    used=set()
    output=[]
    cursor=0
    for index,bar in enumerate(context):
        end=bar.t+step
        while cursor<len(pivots) and pivots[cursor][0]<=bar.t:
            _,side,stamp,level=pivots[cursor]
            previous[side]=latest[side]
            latest[side]=(stamp,level)
            visible[side].append((stamp,level))
            cursor+=1
        for side in (1,-1):
            candidate=active[side]
            if candidate is None:
                bos=latest[side]
                prior_bos=previous[side]
                if bos is None or prior_bos is None or not (
                    bos[1]>prior_bos[1] if side==-1 else bos[1]<prior_bos[1]):
                    continue
                crossed=((bar.c>bos[1] if side==-1 else bar.c<bos[1])
                         if break_mode=='body-close' else
                         (bar.h>bos[1] if side==-1 else bar.l<bos[1]))
                if not crossed:
                    continue
                choch=protected_swing(visible[-side],side,bos[0])
                prior_choch=protected_swing(visible[-side],side,prior_bos[0],bos[0])
                trend=(choch is not None and prior_choch is not None and
                       (choch[1]>prior_choch[1] if side==-1
                        else choch[1]<prior_choch[1]))
                if not trend:
                    continue
                key=(side,bos[0],choch[0])
                if key in used:
                    continue
                used.add(key)
                # A BOS and opposite CHoCH in one candle have unknown order.
                opposite_broken=((bar.c<choch[1] if side==-1 else bar.c>choch[1])
                                 if break_mode=='body-close' else
                                 (bar.l<choch[1] if side==-1 else bar.h>choch[1]))
                if opposite_broken:
                    continue
                active[side]=dict(start=bar.t,bos=bos,choch=choch,
                                  point_a=bar.h if side==-1 else bar.l,point_a_time=bar.t)
                continue
            if bar.t-candidate['start']>=WAIT:
                active[side]=None
                continue
            extreme=bar.h if side==-1 else bar.l
            extended=side*(extreme-candidate['point_a'])<0
            if extended:
                candidate['point_a']=extreme
                candidate['point_a_time']=bar.t
            broken=candidate['choch'][1]
            crossed=((bar.c<broken if side==-1 else bar.c>broken)
                     if break_mode=='body-close' else
                     (bar.l<broken if side==-1 else bar.h>broken))
            if not crossed:
                continue
            active[side]=None
            # The order of a new extreme and CHoCH in one candle is unknown.
            if extended or side*(broken-candidate['point_a'])<=0:
                continue
            try:
                levels=plan(candidate['point_a'],broken,side,
                            price_tick(context[max(0,index-199):index+1]))
            except ValueError:
                continue
            ready=end
            output.append(dict(id=f"bos-choch-{frame}-{candidate['bos'][0]}-{candidate['choch'][0]}-{side}",
                               frame=frame,side=side,start=candidate['start'],
                               ready=ready,expires=ready+WAIT,step=step,levels=levels,
                               signal=dict(kind='CHoCH',point_a=candidate['point_a'],
                                           point_a_time=candidate['point_a_time'],
                                           old=candidate['bos'][1],old_time=candidate['bos'][0],
                                           broken=broken,broken_time=candidate['choch'][0],
                                           choch_time=bar.t,
                                           break_type=break_mode,
                                           structure_rule='external-protected'),
                               status='Ready',updated=ready))
    return output


def sources(five,now,higher=None):
    higher=higher or {}
    one=closed_higher([b for b in higher.get('1h',[]) if b.t+TF['1h']<=now],
                      '2h',TF['1h']) if higher.get('1h') else None
    return {frame:[b for b in (data if data is not None else closed_higher(
        [b for b in five if b.t+300<=now],frame)) if b.t+TF[frame]<=now]
        for frame,data in {'1h':higher.get('1h'),'2h':one,'4h':higher.get('4h')}.items()}


def scan(five,now,higher=None):
    candles=sources(five,now,higher)
    return [row for frame in FRAMES for row in scan_frame(five,frame,now,candles[frame])]
