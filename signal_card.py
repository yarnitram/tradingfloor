"""Trading Floor portrait Discord card. Only closed cached candles are plotted."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from io import BytesIO
import os
from PIL import Image, ImageDraw, ImageFont
from lifecycle import price, reward, retrace, explanation

WHITE='#f7faff'
GOLD='#ffcf47'
MUTED='#a9bddb'
RED='#ff716c'
GREEN='#36dbbd'
BLUE='#407bff'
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
            src.putpixel((x,y),(int(5+18*glow+42*reflection),
                                int(13+56*glow+35*reflection),
                                int(32+156*glow+19*reflection)))
    return src.resize((1080,1350),Image.Resampling.BICUBIC)


def chart(r,data):
    img=backdrop().copy()
    d=ImageDraw.Draw(img)
    def text(x,y,value,size,color=WHITE,bold=False,width=None,right=False):
        f=font(size,bold)
        while width and d.textlength(value,font=f)>width and size>12:
            size-=1
            f=font(size,bold)
        d.text((x,y),value,font=f,fill=color,anchor='rt' if right else 'lt')
    def box(x,y,x2,y2,fill,edge='#234682',radius=18):
        d.rounded_rectangle((x,y,x2,y2),radius,fill,edge,2)

    d.rectangle((0,0,7,1349),fill=GOLD)
    dt=datetime.fromtimestamp(r['updated'],PHT)
    side='LONG' if r['side']==1 else 'SHORT'
    lev=r['levels']
    entry,sl,tp=(lev[k] for k in ('entry','sl','tp'))
    bars=data['5m'][-66:]
    text(48,43,'TRADING FLOOR    /    MEXC FUTURES',19,GOLD,True)
    text(1032,43,dt.strftime('%d %b %Y   ·   %H:%M PHT').upper(),19,MUTED,True,right=True)
    text(44,94,'$'+r['symbol'].removesuffix('_USDT'),82,WHITE,True,975)
    text(49,202,'4H CRT    ·    '+side+'    /    USDT',25,MUTED,True)
    status={'Ready':'SETUP READY','Open':'ENTRY FILLED','SL':'STOP HIT','TP':'TARGET HIT',
            'Ambiguous':'AMBIGUOUS','Expired':'EXPIRED'}.get(r['status'],r['status'].upper())
    d.rounded_rectangle((47,259,407,309),24,fill='#225bff')
    text(70,274,side+'   /   '+status,20,WHITE,True,316)
    ratio=r.get('atr')
    if ratio is not None:
        text(1031,274,f'C1 RANGE    {ratio:.2f}× ATR',20,MUTED,True,right=True)

    box(46,332,1034,828,'#101824',BLUE,23)
    text(72,356,'5M   /   EXECUTION',17,MUTED,True)
    text(1008,356,'CLOSE   '+price(bars[-1].c),17,WHITE,True,right=True)
    left,right,top,bottom=68,1011,411,765
    values=[entry,sl,tp]+[p for b in bars for p in (b.l,b.h)]
    lo,hi=min(values),max(values)
    def Y(p):
        return round(bottom-(bottom-top)*(p-lo)/(hi-lo or 1))
    for i in range(6):
        y=top+i*(bottom-top)/5
        d.line((left,y,right,y),fill='#223044')
    end=746
    dx=(end-left)/len(bars)
    for i in range(4):
        x=left+i*(end-left)/3
        d.line((x,top,x,bottom),fill='#202d43')
        stamp=datetime.fromtimestamp(bars[round(i*(len(bars)-1)/3)].t,PHT)
        text(x,789,stamp.strftime('%H:%M'),15,MUTED)
    text(1008,789,'PHT',15,MUTED,True,right=True)
    for level,shade in ((sl,'#43222e'),(tp,'#0e363b')):
        a,b=sorted((Y(entry),Y(level)))
        d.rectangle((end,a,right,b),fill=shade)
    broken=r.get('signal',{}).get('broken')
    if broken is not None and lo<=broken<=hi:
        y=Y(broken)
        for x in range(left,end,12):
            d.line((x,y,x+5,y),fill='#8e9fc2')
    for i,b in enumerate(bars):
        x=left+(i+.5)*dx
        c=GREEN if b.c>=b.o else RED
        d.line((x,Y(b.h),x,Y(b.l)),fill=c,width=2)
        a,z=sorted((Y(b.o),Y(b.c)))
        d.rectangle((x-dx*.32,a,x+dx*.32,max(z,a+2)),fill=c)
    levels=[(sl,'SL',RED),(entry,'ENTRY',GREEN),(tp,'TP',GREEN)]
    alt=retrace(r)
    if alt is not None and lo<=alt<=hi:
        levels.append((alt,'0.618',GOLD))
    previous=top-36
    for i,(p,key,c) in enumerate(sorted(levels,reverse=True)):
        y=Y(p)
        pos=min(bottom-31*(len(levels)-i-1),max(y,previous+31))
        previous=pos
        d.line((end,y,end+22,y,end+32,pos),fill=c,width=2)
        text(end+40,pos-7,key+'  '+price(p),17,c,True,220)
    for i,(key,value) in enumerate([('ENTRY',price(entry)),('STOP',price(sl)),('TARGET',price(tp)),('R  :  R',reward(r))]):
        x=46+i*250
        box(x,854,x+237,973,'#0c2250',GOLD if i==3 else '#234682')
        text(x+17,875,key,17,GOLD,True)
        text(x+17,916,value,31,WHITE,True,205)

    box(46,998,1034,1279,'#0b1e45')
    d.rounded_rectangle((46,1021,52,1256),3,fill=GOLD)
    text(80,1028,'THE SETUP',26,GOLD,True)
    for i,line in enumerate(explanation(r)):
        text(80,1081+42*i,line,24,WHITE,False,920)
    d.line((80,1213,1000,1213),fill='#264575')
    tags=r.get('bias') or {}
    bias='     /     '.join(tf.upper()+'  '+tags.get(tf,'N/A') for tf in ('4h','15m','5m'))
    text(80,1233,'BIAS AT READY    '+bias,18,MUTED,True,910)
    text(48,1307,'PAPER TRADING',16,GOLD,True)
    text(1031,1307,'Not financial advice',16,MUTED,right=True)
    buf=BytesIO()
    img.save(buf,'PNG',compress_level=3)
    return buf.getvalue()
