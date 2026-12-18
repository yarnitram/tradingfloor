from pathlib import Path
import csv,json,math,itertools
out=Path('data/filters-20260805')
table=list(csv.DictReader((out/'comparison.csv').open()))
ledger=list(csv.DictReader((out/'ledger.csv').open()))
assert len(table)==27
for m in table:
    a=[r for r in ledger if r['mode']==m['mode'] and r['rule']==m['rule'] and r['netR']]
    a.sort(key=lambda r:(r['eventUTC'],r['symbol'],r['execution']))
    eq=peak=dd=streak=worst=0
    for r in a:
        x=float(r['netR'])
        eq+=x
        peak=max(eq,peak)
        dd=max(dd,peak-eq)
        streak=streak+1 if x<0 else 0
        worst=max(streak,worst)
        if m['rule'].endswith('UTC'):assert int(r['readyUTC'][11:13])//8==int(m['rule'][:2])//8
        if m['rule'].startswith('15m'):assert m['rule'][4:] in r['zones'].split()
        if m['rule']=='4h aligned':assert r['bias']==('Bullish' if r['side']=='1' else 'Bearish')
    assert len(a)==int(m['n']) and math.isclose(eq,float(m['net'])) and math.isclose(dd,float(m['dd'])) and worst==int(m['streak'])
    if int(m['excluded']):print('unresolved',m['mode'],m['rule'],m['excluded'])
html="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Trading Floor | Filter study</title>
<style>body{background:#f4f6f4;color:#17303b;font:16px/1.55 'Segoe UI',sans-serif;max-width:1180px;margin:4% auto;padding:0 3%}h1{font-size:clamp(29px,4vw,46px);line-height:1.1;letter-spacing:-1px;margin:14px 0}small{letter-spacing:2px;font-weight:bold;color:#076958}section{background:white;padding:20px;border-radius:16px;overflow:auto;margin:22px 0;border:1px solid #dce2df}table{width:100%;font-size:14px;font-variant-numeric:tabular-nums;border-collapse:collapse}td,th{padding:10px 8px;white-space:nowrap;text-align:right;border-bottom:1px solid #e1e6e8}td:first-child,th:first-child{text-align:left;font-weight:600}tr:nth-child(2){background:#eef4fa}tr:hover{background:#edf7f1}.neg{color:#a33516}.pos{color:#086654}td:nth-child(4){font-weight:bold}a{color:#125690}h2{margin:0 0 10px;font-size:21px}p{max-width:91ch}button{font:inherit;border:1px solid #bbc9ce;background:white;border-radius:20px;padding:6px 16px;cursor:pointer;margin:4px}button[aria-pressed=true]{color:white;background:#183843}</style>
<small>TRADING FLOOR &nbsp; / &nbsp; 180-DAY REPLAY</small>
<h1>Which filters held up across both halves?</h1>
7 February – 5 August 2026 UTC &nbsp; · &nbsp; BTC and ETH on MEXC &nbsp; · &nbsp; Paper simulation
<p>Each row changes one rule against the blue baseline. Results are in units of initial stop risk (R). Compare total net R with the two 90-day periods, then check the drawdown and doubled-cost result.</p>
<div id=buttons></div>"""
for mode in ['Combined','CHoCH','MSS']:
    html+=f'<section id="{mode}"><h2>{mode}</h2><table><tr>'+''.join('<th>'+k for k in ['Rule','Closed','Win %','Net R','Feb 7–May 7','May 8–Aug 5','BTC','ETH','Max DD','Loss streak','2x costs'])
    for r in table:
        if r['mode']!=mode:continue
        html+=f"<tr><td>{r['rule']}<td>{r['n']}<td>{int(r['wins'])/int(r['n']):.1%}"
        for k in ['net','first','second','btc','eth','dd','streak','double']:
            v=float(r[k])
            html+=('<td>'+str(int(v)) if k=='streak' else f'<td>{v:.2f}' if k=='dd' else f'<td class="{("pos" if v>0 else "neg")}">{v:+.2f}')
    html+='</table></section>'
html+="""<h2>Reading the figures</h2>
<p>Combined, CHoCH and MSS each use the first eligible structure break. After that choice, filters accept or reject setups at readiness. Session windows use UTC readiness time, with the end hour excluded. Gap filters require a same-direction 15-minute tag, without requiring a price retest. The bias filter requires the four-hour trend to agree with direction.</p>
<p>Identical fills count once within each row. Rows may overlap and cannot be added. Caps reject fills through the exit candle. Simultaneous fills prioritize earlier readiness, then symbol and setup ID. Returns accrue on exit. The first half includes trades closing exactly at the boundary. Only resolved outcomes contribute. Max DD is the largest closed-trade decline from a prior peak. There is no compounding or margin model.</p>
<p>Each side assumes 2 basis points in fees and 1 in slippage. Funding is signed, prorated at 1 basis point per eight hours with longs paying. The stress column doubles all three. These assumptions are illustrative. Multiple comparisons make the best observed result exploratory.</p>
<a href="comparison.csv">Summary CSV</a> &nbsp; / &nbsp; <a href="ledger.csv">Trade ledger</a>
<script>const panels=[...document.querySelectorAll('section')];for(const name of ['All',...panels.map(p=>p.id)]){let b=document.createElement('button');b.textContent=name;b.setAttribute('aria-pressed',name==='All');b.onclick=()=>{for(const p of panels)p.hidden=name!=='All'&&p.id!==name;for(const t of document.querySelectorAll('button'))t.setAttribute('aria-pressed',t===b)};document.getElementById('buttons').append(b)}</script></html>"""
(out/'report.html').write_text(html,encoding='utf8')
print('Verified',len(table),len(ledger))
