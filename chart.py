from PIL import Image,ImageDraw,ImageFont
from datetime import datetime,timezone,timedelta
from io import BytesIO
from engine import TF
import os

def stamp(t):
    return datetime.fromtimestamp(t,timezone(timedelta(hours=8))).strftime('%d %b %Y   %H:%M PHT')

def chart(r,data):
    img=Image.new('RGB',(1280,810),'#0c131e')
    g=ImageDraw.Draw(img)
    white='#f1f5fa'; grey='#92a6bb'; green='#47e2bc'; red='#ff807f'; gold='#ffc76c'
    color=green if r['side']==1 else red
    def label(x,y,s,n=18,c=white,b=False):
        font=('arialbd.ttf' if b else 'arial.ttf') if os.name=='nt' else ('DejaVuSans-Bold.ttf' if b else 'DejaVuSans.ttf')
        try: f=ImageFont.truetype(font,n)
        except OSError: f=ImageFont.load_default(n)
        g.text((x,y),str(s),font=f,fill=c,anchor='lt')
    label(34,22,r['exchange'].upper()+'    /    '+r['name']+'    /    PAPER ONLY',17,grey,True)
    symbol=r['symbol'].replace('_',' / ')
    if r.get('market_chart') and len(symbol)>29:
        symbol=symbol[:23]+'...USDT'
    label(34,58,symbol,22 if len(symbol)>18 else 30,white,True)
    market=r.get('market_chart')
    if market:
        ratio=r.get('atr')
        value=f'{ratio:.2f}x' if ratio is not None else 'Unavailable'
        label(795,22,'C1 RANGE / PRIOR ATR(14)     '+value,18,gold,True)
    label(505 if market else 405,61,('LONG' if r['side']==1 else 'SHORT')+'    '+r['status'].upper(),24,color,True)
    label(965,66,stamp(r['updated']),18,grey)
    lv=r.get('levels',{})
    for i,(k,c) in enumerate([('entry',gold),('sl',red),('tp',green)]):
        x=34+315*i
        label(x,123,k.upper(),16,c,True)
        label(x,150,format(lv[k],'.9g') if lv else 'Pending',26,white,True)
    label(980,123,'STRUCTURE',16,grey,True)
    label(980,150,r.get('signal',{}).get('kind','Watching'),24,white,True)
    def plot(x,y,w,h,tf,kind):
        g.rounded_rectangle((x,y,x+w,y+h),14,'#141f2f')
        label(x+16,y+16,tf.upper()+'    /    '+kind,16,white,True)
        limit=r['updated']
        if kind=='CRT': limit=min(limit,r['close'])
        bars=[b for b in data[tf] if b.t+TF[tf]<=limit or (limit>=b.t and limit<b.t+TF[tf] and b==data[tf][-1] and r["status"] in ("Potential","Open"))][-60 if kind=='EXECUTION' else -24:]
        lines=[]
        if kind=='EXECUTION':
            lines=[(v,dict(tp='TP1',tp2='TP2').get(k,k.upper()),
                    dict(entry=gold,sl=red,tp=green,tp2='#90c5ff')[k]) for k,v in lv.items()]
            if 'signal' in r: lines.append((r['signal']['broken'],'Break','#abb6ff'))
        if kind=='CRT': lines=[(v,k,gold) for v,k in zip(r['range'],['Low','High'])]
        if kind=='ZONES':
            for k,v in r.get('zones',{}).items(): lines.extend([(v[0],k,green),(v[1],'',green)])
        if not bars: return
        values=[p for b in bars for p in (b.l,b.h)]+[v for v,_,_ in lines]
        lo,hi=min(values),max(values)
        def Y(v): return y+h-34-(h-96)*(v-lo)/(hi-lo or 1)
        right=x+w-(161 if market else 138)
        if market and kind=='CRT' and len(bars)>1:
            dx=(right-x-16)/len(bars)
            for j,shade in [(2,'#203953'),(1,'#433723')]:
                a=right-j*dx
                g.rectangle((a,y+42,a+dx-1,y+h-20),fill=shade)
        for j in range(5):
            p=lo+(hi-lo)*j/4
            g.line((x+14,Y(p),right,Y(p)),fill='#263449')
            if (not market or not lines) and all(abs(Y(p)-Y(v))>17 for v,_,_ in lines): label(right+9,Y(p)-6,format(p,'.7g'),14,grey)
        dx=(right-x-16)/len(bars)
        for j,b in enumerate(bars):
            a=x+16+dx*(j+.5)
            c=green if b.c>=b.o else red
            g.line((a,Y(b.h),a,Y(b.l)),c,2)
            u,v=sorted([Y(b.c),Y(b.o)])
            g.rectangle((a-min(10,dx*.31),u,a+min(10,dx*.31),max(v,u+1)),c)
        prev=y+32
        remaining=sum(bool(k) for _,k,_ in lines)
        for p,k,c in sorted(lines,reverse=True):
            for a in range(x+14,right,10): g.line((a,Y(p),a+6,Y(p)),c)
            if k:
                remaining-=1
                at=max(prev+17,Y(p))
                if market:
                    at=min(at,y+h-19-remaining*17)
                    g.line((right,Y(p),right+6,at),c)
                label(right+8,at-6,k+' '+format(p,'.7g'),13,c,True)
                prev=at
    plot(30,202,766,492,r['small'],'EXECUTION')
    plot(812,202,438,238,r['frame'],'CRT')
    plot(812,456,438,238,r['mid'],'ZONES')
    bias='     /     '.join(k.upper()+'  '+v for k,v in r.get('bias',{}).items())
    label(32,719,('BIAS AT READY    ' if market else 'BIAS    ')+(bias or 'Unavailable'),17,white)
    if market:
        label(838,719,'C1  Reference',16,'#90c5ff',True)
        label(1035,719,'C2  Sweep',16,gold,True)
    label(32,763,('CRT RANGE    ' if market else 'POI    ')+ ' - '.join(format(v,'.8g') for v in r['range'])+'      |      Confluence    '+(', '.join(r.get('zones',{})) or 'None recorded'),17,grey)
    buf=BytesIO()
    img.save(buf,'PNG')
    return buf.getvalue()

