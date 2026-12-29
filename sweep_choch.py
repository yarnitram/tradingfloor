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


def scan_frame(five,frame,now,higher=None,break_mode='wick-or-close'):
    """Trade only a break of the locked external A/B range on this timeframe."""
    step=TF[frame]
    context=[b for b in higher if b.t+step<=now] if higher is not None else closed_higher(
        [b for b in five if b.t+300<=now],frame)
    pivots=swings(context,step)
    visible={1:[],-1:[]}
    direction=0
    high=low=None
    bos_time=bos_level=None
    has_continuation=False
    path=[]
    output=[]
    cursor=0
    for index,bar in enumerate(context):
        end=bar.t+step
        while cursor<len(pivots) and pivots[cursor][0]<=bar.t:
            _,side,stamp,level=pivots[cursor]
            visible[side].append((stamp,level))
            cursor+=1
        if not visible[-1] or not visible[1]:
            continue
        if high is None:
            high=visible[-1][-1]
            low=visible[1][-1]
        up=(bar.c>high[1] if break_mode=='body-close' else bar.h>high[1])
        down=(bar.c<low[1] if break_mode=='body-close' else bar.l<low[1])
        # A candle touching both sides has no knowable event order.
        if up and down:
            continue
        if not direction:
            if not (up or down):
                continue
            direction=1 if up else -1
            bos_level=high[1] if up else low[1]
            bos_time=bar.t
            has_continuation=False
            if up:
                low=visible[1][-1]
                high=(bar.t,bar.h)
                path=[dict(time=low[0],price=low[1],label='L'),
                      dict(time=high[0],price=high[1],label='H')]
            else:
                high=visible[-1][-1]
                low=(bar.t,bar.l)
                path=[dict(time=high[0],price=high[1],label='H'),
                      dict(time=low[0],price=low[1],label='L')]
            continue
        if direction==1 and up:
            # Only a new range-high break can promote a pullback low to HL.
            leg=[p for p in visible[1] if high[0]<p[0]<bar.t]
            protected=min(leg,key=lambda p:(p[1],p[0])) if leg else None
            if protected and (bar.c<protected[1] if break_mode=='body-close' else
                              bar.l<protected[1]):
                continue
            if protected and protected[1]>low[1]:
                bos_level=high[1]
                bos_time=bar.t
                has_continuation=True
                low=protected
                path.append(dict(time=low[0],price=low[1],label='HL'))
                high=(bar.t,bar.h)
                path.append(dict(time=high[0],price=high[1],label='HH'))
            elif bar.h>high[1]:
                high=(bar.t,bar.h)
                path[-1]=dict(time=high[0],price=high[1],label=path[-1]['label'])
            continue
        if direction==-1 and down:
            leg=[p for p in visible[-1] if low[0]<p[0]<bar.t]
            protected=max(leg,key=lambda p:(p[1],-p[0])) if leg else None
            if protected and (bar.c>protected[1] if break_mode=='body-close' else
                              bar.h>protected[1]):
                continue
            if protected and protected[1]<high[1]:
                bos_level=low[1]
                bos_time=bar.t
                has_continuation=True
                high=protected
                path.append(dict(time=high[0],price=high[1],label='LH'))
                low=(bar.t,bar.l)
                path.append(dict(time=low[0],price=low[1],label='LL'))
            elif bar.l<low[1]:
                low=(bar.t,bar.l)
                path[-1]=dict(time=low[0],price=low[1],label=path[-1]['label'])
            continue
        if not ((direction==1 and down) or (direction==-1 and up)):
            continue
        side=-direction
        point_a,broken=(high,low) if side==-1 else (low,high)
        # A new extreme and opposite break in one candle have unknown order.
        same_extreme=(bar.h>high[1] if side==-1 else bar.l<low[1])
        if same_extreme or side*(broken[1]-point_a[1])<=0:
            continue
        if has_continuation and bos_time is not None and bar.t-bos_time<WAIT:
            try:
                levels=plan(point_a[1],broken[1],side,
                            price_tick(context[max(0,index-199):index+1]))
            except ValueError:
                levels=None
            if levels:
                ready=end
                signal=dict(kind='CHoCH',point_a=point_a[1],point_a_time=point_a[0],
                            old=point_a[1],old_time=point_a[0],
                            broken=broken[1],broken_time=broken[0],
                            idm=bos_level,idm_time=bos_time,choch_time=bar.t,
                            break_type=break_mode,structure_rule='external-range-v1',
                            structure_path=path[-24:])
                output.append(dict(id=f'bos-choch-{frame}-{bos_time}-{broken[0]}-{side}',
                                   frame=frame,side=side,start=bos_time,
                                   ready=ready,expires=ready+WAIT,step=step,levels=levels,
                                   signal=signal,status='Ready',updated=ready))
        # The broken range begins the opposite external direction.
        path.append(dict(time=bar.t,price=bar.l if side==-1 else bar.h,
                         label='LL' if side==-1 else 'HH'))
        direction=side
        bos_level=broken[1]
        bos_time=bar.t
        has_continuation=False
        if side==-1:
            low=(bar.t,bar.l)
        else:
            high=(bar.t,bar.h)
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
