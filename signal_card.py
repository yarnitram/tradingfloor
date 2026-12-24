"""Trading Floor portrait Discord card. Only closed cached candles are plotted."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from io import BytesIO
from math import log
import os
from PIL import Image, ImageDraw, ImageFont
from lifecycle import price, reward, retrace, explanation

WHITE='#e9f1f8'
GOLD='#ffd078'
MUTED='#9badc3'
RED='#ff867f'
GREEN='#52dfba'
BLUE='#80baff'
BG='#0a111b'
PANEL='#101c29'
STROKE='#253749'
PHT=timezone(timedelta(hours=8))


@lru_cache(maxsize=96)
def font(size,bold):
    name=('arialbd.ttf' if bold else 'arial.ttf') if os.name=='nt' else (
        'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')
    try:
        return ImageFont.truetype(name,size)
    except OSError:
        return ImageFont.load_default(size)


@lru_cache(maxsize=1)
def backdrop():
    # Blend a small gradient once and scale it for all alerts.
    src=Image.new('RGB',(108,135))
    for y in range(135):
        for x in range(108):
            glow=max(0,1-((x/128)**2+(y/98)**2)**.5)**1.5
            reflection=max(0,1-(((108-x)/76)**2+((135-y)/65)**2)**.5)
            src.putpixel((x,y),(int(10+3*glow+2*reflection),
                                int(17+17*glow+18*reflection),
                                int(27+18*glow+15*reflection)))
    return src.resize((1080,1350),Image.Resampling.BICUBIC)


def crt_panel(img,r,bars,y):
    d=ImageDraw.Draw(img)
    frame=r.get('frame','4h')
    step=86400 if frame=='1d' else 14400
    low,high=r['range']
    long=r['side']==1
    start=int(r['id'].split('-')[1])
    c2=next(b for b in bars if b.t==start)
    sweep=c2.l if long else c2.h
    candles=bars[-12:]
    d.rounded_rectangle((46,y,1034,y+367),22,PANEL,STROKE,2)
    def label(x,h,value,color,size=18,bold=True,maxwidth=260):
        while size>11 and d.textlength(value,font=font(size,bold))>maxwidth:
            size-=1
        d.text((x,y+h),value,font=font(size,bold),fill=color,anchor='lt')
    label(72,23,frame.upper()+'   /   CRT RANGE',WHITE,20)
    label(650,24,'C1  Reference',MUTED,17)
    label(843,24,'C2  Sweep',GOLD,17)
    if r.get('_partial_4h') is not None:
        label(837,48,'LIVE / PARTIAL',GREEN,14,maxwidth=190)
    left,right=74,693
    dx=(right-left)/len(candles)
    bottom,top=y+303,y+80
    lo=min(low,min(b.l for b in candles))
    hi=max(high,max(b.h for b in candles))
    log_scale=lo>0
    if log_scale: lo,hi=log(lo),log(hi)
    def Y(p):
        return round(bottom-((log(p) if log_scale else p)-lo)/(hi-lo or 1)*(bottom-top))
    for j in range(5):
        yy=top+j*(bottom-top)/4
        d.line((left,yy,right,yy),fill=STROKE)
    if r['status']=='Swept' and r.get('body'):
        body_low,body_high=r['body']
        d.rectangle((left,Y(body_high),right,Y(body_low)),fill='#17333c')
        for p in (body_low,body_high):
            d.line((left,Y(p),right,Y(p)),fill=GREEN,width=2)
    for t,name,color,ink in ((start-step,'C1','#17333c',MUTED),
                             (start,'C2','#2b3028',GOLD),
                             (start+step,'C3','#17333c',GREEN),
                             (r.get('_partial_4h'),'LIVE','#143a35',GREEN)):
        j=next((i for i,b in enumerate(candles) if b.t==t),None)
        if j is None: continue
        x=left+dx*j
        d.rectangle((x,top-10,x+dx-1,bottom+10),fill=color)
        label(x+dx/2-14,322,name,ink,15,maxwidth=dx)
    for i,b in enumerate(candles):
        x=left+dx*(i+.5)
        color=GREEN if b.c>=b.o else RED
        d.line((x,Y(b.h),x,Y(b.l)),color,3)
        a,z=sorted((Y(b.o),Y(b.c)))
        d.rectangle((x-dx*.26,a,x+dx*.26,max(z,a+2)),fill=color)
    levels=[(high,'CRT HIGH',BLUE),(low,'CRT LOW',BLUE),
            (sweep,'SWEEP LOW' if long else 'SWEEP HIGH',GOLD)]
    previous=top-70
    for i,(p,name,c) in enumerate(sorted(levels,reverse=True)):
        actual=Y(p)
        at=min(bottom-(2-i)*71,max(actual,previous+71))
        previous=at
        if c==GOLD:
            x=right-dx/2
            d.ellipse((x-6,actual-6,x+6,actual+6),outline=GOLD,width=3)
            d.line((x+6,actual,right,actual),fill=c,width=2)
        else:
            for x in range(left,right,12):
                d.line((x,actual,x+7,actual),fill=c,width=2)
        d.line((right,actual,right+12,actual,right+44,at,right+57,at),fill=c,width=2)
        label(766,at-y-20,name,c,16)
        label(766,at-y+3,price(p),WHITE,23,maxwidth=244)
    when=datetime.fromtimestamp(r['updated'] if r['status']=='Swept' else c2.t+2*step,PHT)
    stamp='Return close' if r['status']=='Swept' else 'C3 close'
    label(74,322,when.strftime(stamp+'   %d %b   %H:%M PHT'),MUTED,16,False,470)


def confirmation(r,data):
    img=backdrop().crop((0,0,1080,864))
    d=ImageDraw.Draw(img)
    d.rectangle((0,0,7,863),fill=GREEN)
    dt=datetime.fromtimestamp(r['updated'],PHT)
    side='LONG' if r['side']==1 else 'SHORT'
    d.text((48,40),'TRADING FLOOR   /   MEXC FUTURES',fill=GREEN,font=font(19,True))
    d.text((1030,42),dt.strftime('%d %b %Y   %H:%M PHT').upper(),anchor='rt',fill=MUTED,font=font(18,True))
    ticker='$'+r['symbol'].removesuffix('_USDT')
    size=72
    while size>16 and d.textlength(ticker,font=font(size,True))>980:
        size-=2
    d.text((45,95),ticker,anchor='lt',font=font(size,True),fill=WHITE)
    frame=r.get('frame','4h')
    d.text((48,204),frame.upper()+' CRT    /    '+side+'    ·    '+r['status'].upper(),fill=WHITE,font=font(26,True))
    if r.get('atr') is not None:
        d.text((1030,210),f"C1 BODY   {r['atr']:.4f}× ATR",anchor='rt',fill=GOLD,font=font(20,True))
    crt_panel(img,r,data[frame],278)
    note=('C2 swept and a closed 5m candle returned inside the C1 body.' if r['status']=='Swept'
          else 'C2 and C3 closed inside C1 body. Waiting for a '+('15m' if frame=='1d' else '5m')+' setup.' if r['status']=='Confirmed'
          else 'Both C1 extremes swept before entry. CRT rejected.' if r['status']=='Failed CRT'
          else 'Entry window expired without a valid setup.')
    d.text((49,697),note,font=font(29,True),fill=WHITE)
    footer='PROVISIONAL C2    /    NO ENTRY LEVELS' if r['status']=='Swept' else 'PAPER TRADING    /    NO ENTRY LEVELS'
    d.text((49,797),footer,font=font(17,True),fill=GREEN)
    buf=BytesIO()
    img.save(buf,'PNG',compress_level=3)
    return buf.getvalue()


def chart(r,data):
    if 'levels' not in r:
        return confirmation(r,data)
    img=backdrop().copy()
    d=ImageDraw.Draw(img)
    def text(x,y,value,size,color=WHITE,bold=False,width=None,right=False):
        f=font(size,bold)
        while width and d.textlength(value,font=f)>width and size>12:
            size-=1
            f=font(size,bold)
        d.text((x,y),value,font=f,fill=color,anchor='rt' if right else 'lt')
    def box(x,y,x2,y2,fill,edge=STROKE,radius=18):
        d.rounded_rectangle((x,y,x2,y2),radius,fill,edge,2)

    d.rectangle((0,0,7,1349),fill=GREEN)
    dt=datetime.fromtimestamp(r['updated'],PHT)
    side='LONG' if r['side']==1 else 'SHORT'
    lev=r['levels']
    entry,sl,tp=(lev[k] for k in ('entry','sl','tp'))
    frame=r.get('frame','4h')
    small='15m' if frame=='1d' else '5m'
    mid='1h' if frame=='1d' else '15m'
    bars=data[small][-48:]
    text(48,43,'TRADING FLOOR    /    MEXC FUTURES',19,GREEN,True)
    text(1032,43,dt.strftime('%d %b %Y   ·   %H:%M PHT').upper(),19,MUTED,True,right=True)
    text(44,94,'$'+r['symbol'].removesuffix('_USDT'),82,WHITE,True,975)
    text(49,202,frame.upper()+' CRT    ·    '+side+'    /    USDT',25,MUTED,True)
    status={'Ready':'SETUP READY','Open':'ENTRY FILLED','SL':'STOP HIT','TP':'TARGET HIT',
            'Ambiguous':'AMBIGUOUS','Expired':'EXPIRED'}.get(r['status'],r['status'].upper())
    d.rounded_rectangle((47,259,407,309),24,fill='#17333c',outline=GREEN,width=2)
    text(70,274,side+'   /   '+status,20,WHITE,True,316)
    ratio=r.get('atr')
    if ratio is not None:
        text(1031,274,f'C1 BODY    {ratio:.4f}× ATR',20,MUTED,True,right=True)

    box(46,332,1034,828,PANEL,STROKE,23)
    text(72,356,small.upper()+'   /   EXECUTION   ·   LOG PRICE',19,WHITE,True)
    text(1008,356,'CLOSE   '+price(bars[-1].c),17,WHITE,True,right=True)
    left,right,top,bottom=68,1011,411,765
    signal=r.get('signal') or {}
    anchors=[signal[k] for k in ('wick','origin') if signal.get(k) is not None]
    values=[entry,sl,tp]+([lev['tp2']] if 'tp2' in lev else [])+anchors+[p for b in bars for p in (b.l,b.h)]
    price_lo,price_hi=min(values),max(values)
    lo,hi=price_lo,price_hi
    log_scale=lo>0
    if log_scale: lo,hi=log(lo),log(hi)
    padding=(hi-lo or 1)*.045
    lo-=padding;hi+=padding
    def Y(p):
        return round(bottom-(bottom-top)*((log(p) if log_scale else p)-lo)/(hi-lo or 1))
    for i in range(6):
        y=top+i*(bottom-top)/5
        d.line((left,y,right,y),fill='#2b3b4b')
    end=694
    dx=(end-left)/len(bars)
    for i in range(4):
        x=left+i*(end-left)/3
        d.line((x,top,x,bottom),fill='#213242')
        stamp=datetime.fromtimestamp(bars[round(i*(len(bars)-1)/3)].t,PHT)
        text(x,789,stamp.strftime('%H:%M'),15,MUTED)
    text(1008,789,'PHT',15,MUTED,True,right=True)
    for level,shade in ((sl,'#51272e'),(tp,'#12443c')):
        a,b=sorted((Y(entry),Y(level)))
        d.rectangle((end,max(top,a),right,min(bottom,b)),fill=shade)
    d.rectangle((end,top,right,bottom),outline=BLUE,width=2)
    broken=signal.get('broken')
    if broken is not None and price_lo<=broken<=price_hi:
        y=Y(broken)
        for x in range(left,end,14):
            d.line((x,y,x+8,y),fill='#c3cbd6',width=2)
        label=('EXTERNAL ' if signal.get('structure')=='external' else '')+signal.get('kind','BREAK')
        text(78,max(top+5,min(bottom-27,y-27)),label+'  '+price(broken),17,WHITE,True,330)
    for i,b in enumerate(bars):
        x=left+(i+.5)*dx
        c=GREEN if b.c>=b.o else RED
        d.line((x,Y(b.h),x,Y(b.l)),fill=c,width=3)
        a,z=sorted((Y(b.o),Y(b.c)))
        d.rectangle((x-dx*.35,a,x+dx*.35,max(z,a+3)),fill=c)
    levels=[(sl,'1.05  SL',RED),(entry,'0.382  ENTRY',BLUE),(tp,'−2  TP1',GREEN)]
    if 'tp2' in lev:
        levels.append((lev['tp2'],'TP2  ·  C1 '+('HIGH' if r['side']==1 else 'LOW'),GOLD))
    alt=retrace(r)
    if alt is not None:
        levels.append((alt,'0.618  REF',GOLD))
    for key,label in (('wick','0  WICK'),('origin','1  SWING')):
        if signal.get(key) is not None:
            levels.append((signal[key],label,MUTED))
    ordered=sorted(((Y(p),p,label,color) for p,label,color in levels),key=lambda row:row[0])
    positions=[]
    for actual,p,label,color in ordered:
        positions.append(max(top+18,actual,positions[-1]+36 if positions else top+18))
    if positions and positions[-1]>bottom-18:
        shift=positions[-1]-(bottom-18)
        positions=[v-shift for v in positions]
    for (actual,p,label,color),at in zip(ordered,positions):
        for x in range(end+2,right-2,12):
            d.line((x,actual,min(x+7,right-2),actual),fill=color,width=2)
        d.line((right-18,actual,right-18,at),fill=color,width=2)
        d.rounded_rectangle((end+9,at-13,right-26,at+13),5,fill='#0c1823')
        text(end+17,at-11,label+'  '+price(p),18,color,True,right-end-51)
    for i,(key,value) in enumerate([('ENTRY',price(entry)),('STOP',price(sl)),('TP1',price(tp)),('R  :  R',reward(r))]):
        x=46+i*250
        box(x,854,x+237,973,PANEL,GOLD if i==3 else STROKE)
        text(x+17,875,key,17,GOLD,True)
        text(x+17,916,value,31,WHITE,True,205)

    box(46,998,1034,1279,PANEL)
    d.rounded_rectangle((46,1021,52,1256),3,fill=GREEN)
    text(80,1028,'THE SETUP',26,GREEN,True)
    for i,line in enumerate(explanation(r)):
        text(80,1081+42*i,line,24,WHITE,False,920)
    d.line((80,1213,1000,1213),fill=STROKE)
    tags=r.get('bias') or {}
    bias='     /     '.join(tf.upper()+'  '+tags.get(tf,'N/A') for tf in (frame,mid,small))
    text(80,1233,'BIAS AT READY    '+bias,18,MUTED,True,910)
    text(48,1307,'PAPER TRADING',16,GREEN,True)
    text(1031,1307,'Not financial advice',16,MUTED,right=True)
    extended=Image.new('RGB',(1080,1740),BG)
    extended.paste(img.crop((0,0,1080,844)),(0,0))
    extended.paste(img.crop((0,844,1080,1350)),(0,1234))
    ImageDraw.Draw(extended).rectangle((0,844,7,1234),fill=GREEN)
    crt_panel(extended,r,data[frame],852)
    img=extended
    buf=BytesIO()
    img.save(buf,'PNG',compress_level=3)
    return buf.getvalue()
