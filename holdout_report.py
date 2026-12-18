import csv,json,math,datetime,itertools
from pathlib import Path
p=Path('data/holdout-20261110')
d=json.loads((p/'results.json').read_text())
a,b=d['start'],d['end']
data=d['results']
trades=list(csv.DictReader((p/'trades.csv').open()))
colors=['#184fa4','#b24919','#007764']
html="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>Trading Floor | 90-day replay</title>
<style>body{margin:4% auto;padding:0 4%;max-width:1060px;background:#f7f8f4;color:#162e38;font:16px/1.55 Segoe UI,Arial}h1{font-size:clamp(28px,4vw,45px);line-height:1.1;letter-spacing:-1px;margin:16px 0}small{letter-spacing:2px;color:#007764;font-weight:bold}section{background:white;border:1px solid #dce2de;border-radius:14px;padding:2%;margin:22px 0;overflow:auto}svg{width:100%;min-width:640px}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:right;white-space:nowrap;padding:10px;border-bottom:1px solid #e0e6e5}th:first-child,td:first-child{text-align:left;font-weight:bold}th{font-size:13px}label{margin-right:22px;font-weight:bold}h2{font-size:19px;margin:6px 0 12px}p{max-width:88ch}a{color:#184fa4}</style>
<small>TRADING FLOOR &nbsp; / &nbsp; PAPER RESEARCH</small><h1>Only MSS finished above zero after costs</h1>
13 Aug – 10 Nov 2026 UTC &nbsp; · &nbsp; MEXC BTC and ETH perpetuals &nbsp; · &nbsp; 90 days
<p>MSS gained 6.16R with a 16.21R peak-to-trough decline. ETH contributed 19.47R while BTC lost 13.31R. Doubling the cost assumptions made all three variants negative.</p>
<section><h2>Cumulative net result in R</h2>"""
table='<section><h2>Closed trades and risk</h2><table><tr><th>Strategy<th>Trades<th>Win rate<th>Gross R<th>Net R<th>Max drawdown R<th>Loss streak<th>2× costs R'
split='<section><h2>Net R by market and by 30-day period</h2><table><tr><th>Strategy<th>BTC<th>ETH<th>Aug 13 – Sep 11<th>Sep 12 – Oct 11<th>Oct 12 – Nov 10'
svg='<svg viewBox="0 0 980 360" role="img" aria-label="Realized net R across 90 days">'
low=math.floor(min(y for m in data.values() for t,y in m['curve'])/10)*10
high=math.ceil(max(y for m in data.values() for t,y in m['curve'])/10)*10
X=lambda t:55+895*(t-a)/(b-a)
Y=lambda v:20+295*(high-v)/(high-low)
for v in range(low,high+1,10):
    svg+=f'<path d="M55 {Y(v)}h895" stroke="{("#9caaa9" if v==0 else "#e4eaea")}"/><text x="44" y="{Y(v)+5}" text-anchor="end">{v}</text>'
for i in range(7):
    t=a+15*i*86400
    svg+=f'<text x="{X(t)}" y="345" text-anchor="middle">{datetime.datetime.fromtimestamp(t,datetime.timezone.utc):%b %d}</text>'
for (name,m),c in zip(data.items(),colors):
    rows=[x for x in trades if x['strategy']==name]
    v=[float(x['netR']) for x in rows]
    eq=[0,*itertools.accumulate(v)]
    assert len(v)==m['n'] and math.isclose(sum(v),m['net'])
    assert math.isclose(max(max(eq[:j+1])-x for j,x in enumerate(eq)),m['dd'])
    assert max(len(list(g)) for k,g in itertools.groupby(v,lambda x:x<0) if k)==m['streak']
    assert all(math.isclose(float(x['grossR'])-sum(float(x[k]) for k in ['feesR','slipR','fundingR']),float(x['netR'])) for x in rows)
    html+=f'<label style="color:{c}"><input checked type=checkbox onchange="document.getElementById(\'{name}\').style.display=this.checked?\'\':\'none\'"> {name} {sum(v):+.2f}R</label>'
    path='M55 '+str(Y(0))+' '.join(f'H{X(t):.2f}V{Y(y):.2f}' for t,y in m['curve'])
    svg+=f'<path id="{name}" d="{path}" stroke="{c}" stroke-width="2.1" fill="none"/>'
    table+=f'<tr><td style="color:{c}">{name}<td>{len(v)}<td>{m["wins"]/len(v):.1%}<td>{m["gross"]:+.2f}<td><b>{sum(v):+.2f}</b><td>{m["dd"]:.2f}<td>{m["streak"]}<td>{m["double"]:+.2f}'
    buckets=[0.,0.,0.]
    for t,y in zip(m['curve'][1:],v): buckets[min(2,(t[0]-a)//2592000)]+=y
    print(name,buckets)
    split+=f'<tr><td>{name}'+''.join(f'<td>{n:+.2f}' for n in [*m['bySymbol'].values(),*buckets])
html+=svg+'</svg></section>'+table+'</table></section>'+split+"""</table></section>
<h2>How to read this replay</h2>
<p>1R equals the planned entry-to-stop risk. Each trade risks one fixed unit. Results accumulate at exit without compounding. Drawdown excludes unrealized losses. Concurrent trades are allowed. Ties sort by symbol then execution ID. The right edge marks midnight Nov 11 UTC.</p>
<p>Seven warm-up days precede the test. Five-minute candles form 15-minute and four-hour bars. CRT v1 uses the first qualifying break of the selected type per setup. Identical fills count once per strategy. Strategies can share trades. A body larger than 60% of the candle range labels a reversal MSS. Other reversals are CHoCH.</p>
<p>Modeled fee 2 basis points and slippage 1 basis point per side. Signed funding is prorated at 1 basis point per eight hours, with longs paying. The stress test doubles all three assumptions. Costs use modeled rates. The replay does not model liquidity, margin limits or execution delays.</p>
<a href="trades.csv">Trade ledger (CSV)</a> · <a href="results.json">Settings and equity data (JSON)</a>"""
(p/'report.html').write_text(html,encoding='utf8')

