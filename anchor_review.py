from pathlib import Path
import csv,json,math
from datetime import datetime,timezone
out=Path('data/engine-audit')
audit=list(csv.DictReader((out/'audit.csv').open()))
flags={r['execution']:r['flag'] for r in audit}
ledger=[r for r in csv.DictReader(open('data/filters-20260805/ledger.csv')) if r['mode']=='Combined' and r['rule']=='Baseline']
assert set(flags)=={r['execution'] for r in ledger} and len(ledger)==474
for reject in [False,True]:
    a=[float(r['netR']) for r in ledger if not reject or flags[r['execution']]=='intact']
    print(len(a),sum(a))
html="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Trading Floor | Anchor review</title>
<style>body{background:#f1f4f4;color:#163444;font:16px/1.55 Segoe UI,Arial;margin:4% auto;padding:0 4%;max-width:1030px}article{background:white;padding:2.5%;margin:24px 0;border-radius:14px;box-shadow:0 1px 4px #1232}h1{line-height:1.1;font-size:clamp(30px,4vw,46px)}h2{font-size:21px;margin:0}small{letter-spacing:2px;color:#00685a;font-weight:bold}svg{width:100%;min-width:680px}div{overflow:auto}p{max-width:88ch}a{color:#07588c}text{font:14px Segoe UI,Arial;fill:#254454}nav{display:flex;gap:14px;flex-wrap:wrap}</style>
<small>TRADING FLOOR &nbsp; / &nbsp; CRT v1 &nbsp; / &nbsp; ENGINE AUDIT</small>
<h1>Which swing should anchor the Fibonacci levels?</h1>
<p>Across 474 distinct fills, 42 selected swings had already been breached by the break candle close. In 39 cases the price also crossed the eventual stop before the signal. These were not live stop-outs. The order was not yet active.</p>
<p>Removing those 42 fills without replacing them changed the modeled result from −102.44R to −75.78R. This retrospective screen uses the same February 7 – August 5 sample that exposed the issue.</p>
<p>Each chart shows 5-minute MEXC candles in UTC. The blue band marks the selected pivot. The gold band marks the break candle. Circles mark the selected swing and confirmation wick. Red markers identify breaches before or during the break. Compare the pivot with the most extreme wick before confirmation.</p>
<nav><a href="#1">Intact swing</a><a href="#3">Beyond stop</a><a href="#5">Beyond swing</a><a href="audit.csv">All 584 setup records</a></nav>"""
for n,item in enumerate(json.loads((out/'examples.json').read_text()),1):
    r=item['record'];b=item['bars'];j=item['signalIndex'];k=item['anchorIndex']
    assert b[k][0]==int(datetime.fromisoformat(r['anchorUTC']).replace(tzinfo=timezone.utc).timestamp())
    title={'intact':'Intact swing','past_stop':'Price crossed the eventual stop','past_anchor':'Price crossed only the swing'}[r['flag']]
    side='Long' if r['side']==1 else 'Short'
    html+=f"""<article id="{n}"><small>CASE 0{n} &nbsp; / &nbsp; {r['symbol']} &nbsp; / &nbsp; {side}</small><h2>{title}</h2><p>{r['kind']} confirmed {r['signalUTC']} UTC · CRT opened {r['crtUTC']} · Sweep detected {r['sweepUTC']}</p><div><svg viewBox="0 0 980 360" role="img" aria-label="{title} {side}">"""
    lo=min(r['sl'],r['protected'],min(z[3] for z in b))
    hi=max(r['sl'],r['protected'],max(z[2] for z in b))
    step=775/len(b)
    X=lambda i:20+step*(i+.5)
    Y=lambda p:310-285*(p-lo)/(hi-lo)
    for i,c in [(k,'#dbeafe'),(j,'#ffedbd')]:
        html+=f'<rect x="{X(i)-step/2}" width="{step}" height="320" fill="{c}"/>'
    for i,(t,o,h,l,c) in enumerate(b):
        x=X(i);color='#087e75' if c>=o else '#b14d45'
        html+=f'<path d="M{x} {Y(h)}V{Y(l)}" stroke="{color}"/><path d="M{x} {Y(o)}V{Y(c)}" stroke="{color}" stroke-width="{step*.62}"/>'
        if k<i<=j and (l<r['anchor'] if side=='Long' else h>r['anchor']):
            html+=f'<circle cx="{x}" cy="{Y(l if side=="Long" else h)}" r="3" fill="#e31414"/>'
        if i%math.ceil(len(b)/6)==0:html+=f'<text x="{x}" y="345" text-anchor="middle">{datetime.fromtimestamp(t,timezone.utc):%H:%M}</text>'
    last=0
    for key,label,color in sorted([('anchor','1 · Swing','#194ba4'),('wick','0 · Wick','#885700'),('sl','Stop','#b32626'),('protected','Break','#525974'),('entry','Entry','#087e75')],key=lambda a:-r[a[0]]):
        y=Y(r[key]);last=max(last+19,y)
        html+=f'<path d="M12 {y}H797L820 {last}" stroke="{color}" stroke-dasharray="4 4" fill="none"/><text x="825" y="{last+4}">{label} {r[key]:,.2f}</text>'
        if key in ('anchor','wick'):html+=f'<circle cx="{X(k if key=="anchor" else j)}" cy="{y}" r="6" fill="none" stroke="{color}" stroke-width="2"/>'
    html+=f"""</svg></div>Pivot {r['anchorUTC']} UTC · Entry {r['entry']:,.2f} · Stop {r['sl']:,.2f} · Target {r['tp']:,.2f}</article>"""
(out/'review.html').write_text(html,encoding='utf8')
print('charts',html.count('<svg'))
