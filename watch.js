'use strict'
const $=id=>document.getElementById(id)
const fmt=x=>x==null?'—':Number(Number(x).toPrecision(9)).toString()
const ratio=x=>x==null?'—':x.toFixed(2)+'×'
const date=t=>new Date(t*1000).toISOString().slice(5,16).replace('T',' ')
const side=d=>d===1?'Long':d===-1?'Short':''
const dailyMode=window.CRT_MODE==='1d',setupFrame=dailyMode?'1d':'4h',setupStep=dailyMode?86400:14400,entryFrame=dailyMode?'15m':'5m'
const stages=['Ready','Open','Confirmed','Low','High','Two-sided','Inside','Unavailable']
let data,results=[],symbol='',choice='',frame=setupFrame,chart=null,barsKey='',generation=0,viewEnd=0,span=70,centered=true
let alerts=false,primed=false,seen=new Set(),lastPoll=0,hover=null,drag=null
const valid=r=>r.sweep&&!r.error&&data.now-r.asof<600
const options=['find','status','dir','kind','atr','sort']
// Display guide only: confirmed 3/3 pivots promote external swings after a range break.
// The CRT scanner remains the authority for setup and result decisions.
function externalPath(bars){
 const width=3,visible={high:[],low:[]},path=[]
 let high=null,low=null,direction=0
 const add=(point,label)=>path.push({time:point[0],price:point[1],label})
 for(let i=0;i<bars.length;i++){
  if(i>=width*2){
   const j=i-width,b=bars[j]
   if(bars.slice(j-width,j+width+1).every((x,k)=>k===width||b[2]>x[2]))visible.high.push([b[0],b[2]])
   if(bars.slice(j-width,j+width+1).every((x,k)=>k===width||b[3]<x[3]))visible.low.push([b[0],b[3]])
  }
  if(!visible.high.length||!visible.low.length)continue
  if(!high){high=visible.high.at(-1);low=visible.low.at(-1)}
  const b=bars[i],up=b[2]>high[1],down=b[3]<low[1]
  if(up&&down)continue
  if(!direction){
   if(!up&&!down)continue
   direction=up?1:-1
   if(up){low=visible.low.at(-1);high=[b[0],b[2]];add(low,'L');add(high,'H')}
   else{high=visible.high.at(-1);low=[b[0],b[3]];add(high,'H');add(low,'L')}
   continue
  }
  if(direction===1&&up){
   const pullback=visible.low.filter(p=>p[0]>high[0]&&p[0]<b[0])
    .sort((a,c)=>a[1]-c[1]||a[0]-c[0])[0]
   if(pullback&&pullback[1]>low[1]&&b[3]>=pullback[1]){
    low=pullback;add(low,'HL');high=[b[0],b[2]];add(high,'HH')
   }else if(b[2]>high[1]){high=[b[0],b[2]];path[path.length-1]={time:high[0],price:high[1],label:path.at(-1).label}}
   continue
  }
  if(direction===-1&&down){
   const pullback=visible.high.filter(p=>p[0]>low[0]&&p[0]<b[0])
    .sort((a,c)=>c[1]-a[1]||a[0]-c[0])[0]
   if(pullback&&pullback[1]<high[1]&&b[2]<=pullback[1]){
    high=pullback;add(high,'LH');low=[b[0],b[3]];add(low,'LL')
   }else if(b[3]<low[1]){low=[b[0],b[3]];path[path.length-1]={time:low[0],price:low[1],label:path.at(-1).label}}
   continue
  }
  if(direction===1&&down&&b[2]<=high[1]){
   add([b[0],b[3]],'LL');direction=-1;low=[b[0],b[3]]
  }else if(direction===-1&&up&&b[3]>=low[1]){
   add([b[0],b[2]],'HH');direction=1;high=[b[0],b[2]]
  }
 }
 return path
}
function rank(r,s){
 const stage=s?.status||r.sweep||'Unavailable'
 const near=s?.status==='Ready'&&r.price&&data.now-r.tick<60?Math.abs(s.levels.entry/r.price-1):Infinity
 return {s,stage,atr:s?s.atr:r.atr,stamp:s?(s.ready||s.start+setupStep):r.period||0,near}
}
function compare(a,b){
 const sort=$('sort').value
 if(sort==='symbol')return 0
 if(sort==='size')return (b.atr||0)-(a.atr||0)
 if(sort==='near'&&a.near!==b.near)return a.near-b.near
 if(sort==='new')return Number(!!b.s)-Number(!!a.s)||b.stamp-a.stamp
 return stages.indexOf(a.stage)-stages.indexOf(b.stage)||b.stamp-a.stamp
}
function matches(r){
 const mode=$('status').value,dir=+$('dir').value,kind=$('kind').value,min=+$('atr').value
 if(!$('find').value.trim()||r.symbol.includes($('find').value.toUpperCase().trim())){
  if(!valid(r))return !dir&&!kind&&!min&&(!mode||mode==='Unavailable')?[rank({...r,sweep:null,atr:null},null)]:[]
  const a=r.active.filter(s=>(!mode||s.status===mode)&&(!dir||s.side===dir)&&(!kind||s.signal?.kind===kind)&&(!min||s.atr>=min)).map(s=>rank(r,s))
  const sweepSide=r.sweep==='Low'?1:r.sweep==='High'?-1:0
  if(!kind&&(!mode||r.sweep===mode||(mode==='One-sided sweep'&&sweepSide))&&(!dir||sweepSide===dir)&&r.atr>=min)a.push(rank(r,null))
  return a.sort(compare)
 }
 return []
}
function cell(el,tag,text,cls=''){
 const n=document.createElement(tag);n.textContent=text;n.className=cls;el.append(n);return n
}
function updateList(reset=false){
 if(!data)return
 results=[]
 for(const r of data.rows){
  const choices=matches(r)
  if(choices.length)results.push({r,choices,top:choices[0]})
 }
 results.sort((a,b)=>compare(a.top,b.top)||a.r.symbol.localeCompare(b.r.symbol))
 if(reset||!results.some(x=>x.r.symbol===symbol)){symbol=results[0]?.r.symbol||'';choice='';centered=true}
 const body=document.createDocumentFragment()
 for(const {r,top} of results){
  const tr=document.createElement('tr');tr.tabIndex=0;tr.dataset.sym=r.symbol
  if(r.symbol===symbol)tr.className='selected'
  const name=cell(tr,'td',r.symbol.replace('_USDT',''))
  cell(name,'small',r.tick?(data.now-r.tick)+'s ago':'No tick')
  const s=top.s
  const stage=cell(tr,'td',top.stage,s?.side===1?'up':s?.side===-1?'down':top.stage==='Unavailable'?'gold':'')
  cell(stage,'small',s?[side(s.side),s.signal?.structure==='external'?'External '+s.signal.kind:s.signal?.kind].join(' '):r.sweep?setupFrame.toUpperCase()+' preview':'')
  cell(tr,'td',fmt(r.price));cell(tr,'td',ratio(top.atr))
  tr.onclick=()=>selectPair(r.symbol)
  tr.onkeydown=e=>{if(e.key==='Enter')tr.click()}
  body.append(tr)
 }
 $('rows').replaceChildren(body);$('count').textContent=results.length+' / '+data.rows.length+' pairs'
 if(reset)document.querySelector('.scroll').scrollTop=0
 detail()
}
function selectPair(sym){
 symbol=sym;choice='';centered=true
 for(const tr of $('rows').children)tr.classList.toggle('selected',tr.dataset.sym===sym)
 detail()
 if(matchMedia('(max-width: 760px)').matches)$('detail').scrollIntoView({behavior:'smooth'})
}
function selection(){
 const group=results.find(x=>x.r.symbol===symbol)
 if(!group)return {}
 const opt=group.choices.find(x=>(x.s?.id||'current')===choice)||group.top
 return {group,r:group.r,s:opt.s,opt}
}
function levels(){
 const {r,s}=selection()
 if(!r||!valid(r))return []
 const bounds=s?s.range:[r.lo,r.hi],a=[]
 if(bounds)a.push(['CRH',bounds[1],'#80baff'],['CRL',bounds[0],'#80baff'])
 if(s?.levels){
  a.push(['Entry',s.levels.entry,'#ffd078'],['SL',s.levels.sl,'#ff867f'],['TP1',s.levels.tp,'#52dfba'])
  if(s.levels.tp2!=null)a.push(['TP2 · C1 '+(s.side===1?'high':'low'),s.levels.tp2,'#80baff'])
 }
 return a
}
function fibLevels(s){
 if(!s?.levels)return []
 const lv=s.levels,signal=s.signal||{},out=[
  ['1.05 SL',lv.sl,'#ff817c'],['0.382 Entry',lv.entry,'#4fe0bc'],['−2 TP1',lv.tp,'#4fe0bc']]
 if(lv.tp2!=null)out.push(['TP2 C1 '+(s.side===1?'high':'low'),lv.tp2,'#f9c45e'])
 if(signal.wick>0&&signal.origin>0){
  const ref=lv.tp2!=null?signal.wick*Math.pow(signal.origin/signal.wick,.618):signal.wick+.618*(signal.origin-signal.wick)
  out.push(['0.618 Ref',ref,'#dce9ff'],['0 Wick',signal.wick,'#dce9ff'],['1 Swing',signal.origin,'#dce9ff'])
 }
 return out.filter(x=>Number.isFinite(x[1])&&x[1]>0)
}
function detail(){
 const {group,r,s,opt}=selection()
 $('title').textContent=r?r.symbol.replace('_',' / '):'No matching pairs'
 $('price').textContent=fmt(r?.price)
 $('levels').replaceChildren();$('setup').replaceChildren()
 $('meta').textContent='';$('context').textContent=''
 if(!r||!valid(r)){
  generation++;chart=null;barsKey='';$('meta').textContent=r?.error||'Waiting for fresh candles or a matching pair';paint();return
 }
 for(const item of group.choices){
  const x=item.s
  $('setup').add(new Option(x?[x.status,side(x.side),x.signal?.structure==='external'?'External '+x.signal.kind:x.signal?.kind||'Awaiting break',date(x.start)+' UTC',ratio(x.atr)].join(' · '):'Current '+setupFrame.toUpperCase()+' range · '+r.sweep+' · '+ratio(r.atr),x?.id||'current'))
 }
 const id=s?.id||'current',changed=choice!==id
 choice=id;$('setup').value=id
 $('meta').textContent='Last tick '+(r.tick?(data.now-r.tick)+'s ago':'unavailable')+' · Scanned '+(data.now-r.asof)+'s ago · Current sweep: '+r.sweep
 for(const [label,value,color] of levels()){
  const el=cell($('levels'),'div','');cell(el,'small',label);cell(el,'b',fmt(value)).style.color=color
 }
 $('context').textContent=s?['CRT '+date(s.start)+' UTC',s.ready?'Ready '+date(s.ready):'Awaiting '+entryFrame+' break',s.status==='Open'?'Filled '+(s.fill?date(s.fill):'—'):'Expires '+date(s.expires),s.bias?.[setupFrame]?setupFrame.toUpperCase()+' '+s.bias[setupFrame]:'',...Object.keys(s.zones||{})].filter(Boolean).join(' · '):'Current reference opened '+date(r.period-setupStep)+' UTC. Live sweeps are provisional.'
 loadChart(r,changed)
}
async function loadChart(r,changed){
 const key=[r.symbol,frame,r.asof].join('/')
 if(barsKey===key){if(changed)position();paint();return}
 const previous=chart
 const ticket=++generation
 barsKey=key
 if(!previous||previous.symbol!==r.symbol||previous.frame!==frame){chart=null;paint()}
 try{
  const res=await fetch('/bars/'+r.symbol+'/'+frame,{signal:AbortSignal.timeout(10000)})
  if(!res.ok)throw Error()
  const next=await res.json()
  if(ticket!==generation)return
  const follow=previous&&viewEnd===previous.bars.length
  chart=next
  chart.structurePath=frame===setupFrame?
   externalPath(chart.bars.filter(b=>b[0]+chart.seconds<=data.now)):[]
  if(changed||!previous||previous.symbol!==r.symbol||previous.frame!==frame)position()
  else if(follow)viewEnd=chart.bars.length
  else viewEnd=Math.max(span,Math.min(chart.bars.length,viewEnd-Math.round((chart.bars[0][0]-previous.bars[0][0])/chart.seconds)))
  paint()
 }catch(e){if(ticket===generation){barsKey='';chart=null;paint();$('ohlc').textContent='Chart unavailable. Retrying…'}}
}
function position(){
 if(!chart)return
 span=Math.min(chart.bars.length,innerWidth<620?72:140)
 const s=selection().s
 const t=s&&(frame===setupFrame?s.start:s.ready||s.start+setupStep)
 const i=t?chart.bars.findIndex(x=>x[0]+chart.seconds>t):-1
 viewEnd=centered&&i>=0?Math.min(chart.bars.length,Math.max(span,i+Math.floor(span*.58))):chart.bars.length
 hover=null
}
const canvas=$('chart')
function paint(){
 const w=canvas.clientWidth,h=canvas.clientHeight,dpr=Math.min(devicePixelRatio||1,2)
 canvas.width=w*dpr;canvas.height=h*dpr
 const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr)
 if(!chart){$('ohlc').textContent=symbol?'Waiting for candle data…':'';return}
 const bars=chart.bars.slice(Math.max(0,viewEnd-span),viewEnd)
 if(!bars.length)return
 const {s,r}=selection(),lines=levels(),fib=fibLevels(s),hasBox=!!s?.levels
 const compact=w<650,left=compact?30:46,top=36,bottom=h-46
 const right=hasBox?w-16:w-(compact?102:158)
 const candleRight=hasBox?left+(right-left)*(compact?.55:.70):right
 const dx=(candleRight-left)/bars.length
 let min=Math.min(...bars.map(x=>x[3]),...lines.map(x=>x[1]),...fib.map(x=>x[1]))
 let max=Math.max(...bars.map(x=>x[2]),...lines.map(x=>x[1]),...fib.map(x=>x[1]))
 const logScale=min>0
 if(logScale){
  min=Math.log(min);max=Math.log(max)
 }
 const pad=(max-min||Math.abs(min)*.01)*.06;min-=pad;max+=pad
 const y=p=>top+(bottom-top)*(max-(logScale?Math.log(p):p))/(max-min||1)
 const x=i=>left+(i+.5)*dx
 function line(a,b,c,d,color,dash=[],width=1){
  ctx.strokeStyle=color;ctx.lineWidth=width;ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(c,d);ctx.stroke();ctx.setLineDash([]);ctx.lineWidth=1
 }
 function text(t,a,b,color){ctx.fillStyle=color;ctx.fillText(t,a,b)}
 ctx.font='11px system-ui'
 for(let i=0;i<6;i++)line(left,top+i*(bottom-top)/5,right,top+i*(bottom-top)/5,'#24384b')
 const start=s?.start||r?.period
 if(hasBox){
  const entryY=y(s.levels.entry),slY=y(s.levels.sl),tpY=y(s.levels.tp)
  for(const [targetY,color,outline] of [[slY,'rgba(255,95,98,.23)','#b45159'],[tpY,'rgba(42,195,151,.20)','#2d8a76']]){
   const yy=Math.min(entryY,targetY),hh=Math.abs(targetY-entryY)
   ctx.fillStyle=color;ctx.fillRect(candleRight,yy,right-candleRight,hh)
   ctx.strokeStyle=outline;ctx.lineWidth=1;ctx.strokeRect(candleRight,yy,right-candleRight,hh)
  }
 }
 for(let i=0;i<bars.length;i++){
  const [t,o,hi,lo,c]=bars[i],color=c>=o?'#36c9ae':'#f06568'
  if(t>=start-setupStep&&t<start+setupStep){
   ctx.fillStyle=t<start?'#639bff25':'#ffd07817';ctx.fillRect(left+i*dx,top,dx,bottom-top)
  }
  line(x(i),y(hi),x(i),y(lo),color,[],1.4)
  ctx.fillStyle=color
  const cw=Math.max(2,Math.min(11,dx*.67))
  ctx.fillRect(x(i)-cw/2,y(Math.max(o,c)),cw,Math.max(2,Math.abs(y(o)-y(c))))
 }
 if(frame===setupFrame){
  const shown=(chart.structurePath||[]).filter(p=>p.time>=bars[0][0]&&p.time<=bars.at(-1)[0])
  if(shown.length){
   ctx.strokeStyle='#3186ff';ctx.lineWidth=2;ctx.setLineDash([]);ctx.beginPath()
   shown.forEach((p,i)=>{const index=bars.findIndex(b=>b[0]===p.time);if(index<0)return
    if(i)ctx.lineTo(x(index),y(p.price));else ctx.moveTo(x(index),y(p.price))})
   ctx.stroke();ctx.font='bold 10px system-ui';ctx.textAlign='center'
   for(const p of shown){const index=bars.findIndex(b=>b[0]===p.time);if(index<0)continue
    const xx=x(index),yy=y(p.price),high=['H','HH','LH'].includes(p.label)
    ctx.fillStyle=high?'#f9c45e':'#67ddc4';ctx.beginPath();ctx.arc(xx,yy,3,0,Math.PI*2);ctx.fill()
    ctx.fillText(p.label,xx,Math.max(top+12,Math.min(bottom-7,yy+(high?-8:15))))}
   ctx.textAlign='start'
  }
 }
 if(s&&frame===setupFrame){
  for(const [label,time] of [['C1',s.start-setupStep],['C2',s.start],['C3',s.start+setupStep]]){
   const i=bars.findIndex(b=>b[0]===time)
   if(i<0)continue
   const price=label==='C2'?(s.side===1?bars[i][3]:bars[i][2]):bars[i][2]
   const yy=y(price),color=label==='C2'?'#f9c45e':'#dce9ff'
   ctx.fillStyle=color;ctx.beginPath();ctx.arc(x(i),yy,3.5,0,Math.PI*2);ctx.fill()
   ctx.font='bold 11px system-ui';text(label,x(i)-9,
    Math.max(top+12,Math.min(bottom-7,yy+(label==='C2'&&s.side===1?16:-9))),color)
  }
 }
 if(s?.signal&&frame===entryFrame){
  const i=bars.findIndex(b=>b[0]+chart.seconds===s.signal.time)
  if(i>=0){
   const signalY=y(s.signal.broken)
   line(x(Math.max(0,i-8)),signalY,x(i),signalY,'#f9c45e',[7,5],2)
   ctx.fillStyle='#3186ff';ctx.beginPath();ctx.arc(x(i),y(bars[i][4]),4,0,Math.PI*2);ctx.fill()
   ctx.font='bold 11px system-ui';text((s.signal.structure==='external'?'External ':'')+(s.signal.kind||'Break'),x(i)+6,
    Math.max(top+12,Math.min(bottom-7,y(bars[i][4])-10)),'#f9c45e')
  }
 }
 if(hasBox){
  for(const [label,p,color] of lines.filter(x=>x[0].startsWith('CR'))){
   line(left,y(p),candleRight,y(p),color,[5,4],1.5)
   ctx.font='bold 10px system-ui';text(label,candleRight-29,y(p)-5,color)
  }
  const ordered=fib.map(([label,p,color])=>({label,p,color,pos:y(p)})).sort((a,b)=>a.pos-b.pos)
  const gap=compact?19:23
  let last=top-gap
  for(const l of ordered){l.row=Math.max(l.pos,last+gap,top+10);last=l.row}
  const overflow=last-(bottom-5)
  if(overflow>0)for(const l of ordered)l.row-=overflow
  for(const l of ordered){
   line(candleRight+2,l.pos,right-3,l.pos,l.color,[5,4],1.5)
   line(right-7,l.pos,right-7,l.row,l.color,[],1.3)
   ctx.fillStyle='#0b1824';ctx.fillRect(candleRight+6,l.row-gap*.62,right-candleRight-19,gap*.94)
   ctx.font='bold '+(compact?10:12)+'px system-ui'
   ctx.save();ctx.beginPath();ctx.rect(candleRight+9,l.row-gap*.6,right-candleRight-24,gap);ctx.clip()
   text(l.label+' '+fmt(l.p),candleRight+10,l.row+4,l.color);ctx.restore()
  }
 }else{
  const labels=lines.map(([label,p,color])=>({label,p,color,pos:y(p)})).sort((a,b)=>a.pos-b.pos)
  let last=top-17
  labels.forEach(l=>{l.row=Math.max(last+17,l.pos);last=l.row})
  last=bottom
  for(const l of labels.reverse()){
   l.row=Math.min(l.row,last-17);last=l.row
   line(left,l.pos,right,l.pos,l.color,l.label.startsWith('CR')?[5,4]:[])
   line(right,l.pos,right+6,l.row,l.color)
   text(l.label+' '+fmt(l.p),right+8,l.row+4,l.color)
  }
 }
 ctx.font='11px system-ui'
 text(date(bars[0][0]),left,h-12,'#9bb1c7')
 text(date(bars.at(-1)[0]),Math.max(left,candleRight-120),h-12,'#9bb1c7')
 const idx=hover==null?bars.length-1:Math.max(0,Math.min(bars.length-1,Math.floor((hover-left)/dx)))
 if(hover!=null)line(x(idx),top,x(idx),bottom,'#cddce4',[3,3])
 const [t,o,hi,lo,c]=bars[idx]
 $('ohlc').textContent=date(t)+' UTC   O '+fmt(o)+'   H '+fmt(hi)+'   L '+fmt(lo)+'   C '+fmt(c)
}
function zoom(factor){
 if(!chart)return
 const n=Math.min(chart.bars.length,Math.max(10,Math.round(span*factor)))
 viewEnd=Math.max(n,Math.min(chart.bars.length,viewEnd===chart.bars.length?viewEnd:viewEnd+Math.round((n-span)/2)))
 span=n;hover=null;paint()
}
canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=[e.clientX,viewEnd];hover=e.offsetX;paint()}
canvas.onpointermove=e=>{
 if(!chart)return
 hover=e.offsetX
 if(drag){
  const w=canvas.clientWidth,compact=w<650,left=compact?30:46
  const right=selection().s?.levels?w-16:w-(compact?102:158)
  const width=(selection().s?.levels?left+(right-left)*(compact?.55:.70):right)-left
  viewEnd=Math.max(span,Math.min(chart.bars.length,drag[1]+Math.round((drag[0]-e.clientX)*span/Math.max(1,width))))
 }
 paint()
}
canvas.onpointerup=canvas.onpointercancel=()=>{drag=null}
canvas.onpointerleave=()=>{hover=null;paint()}
$('plus').onclick=()=>zoom(.7);$('minus').onclick=()=>zoom(1.4)
$('focus').onclick=()=>{centered=true;position();paint()}
$('latest').onclick=()=>{centered=false;position();paint()}
$('setup').onchange=()=>{choice=$('setup').value;centered=true;detail();position();paint()}
for(const b of document.querySelectorAll('[data-tf]'))b.onclick=()=>{
 frame=b.dataset.tf
 for(const t of document.querySelectorAll('[data-tf]'))t.setAttribute('aria-pressed',t===b)
 detail()
}
new ResizeObserver(paint).observe(canvas)
for(const id of options)$(id).oninput=()=>updateList(true)
$('reset').onclick=()=>{for(const id of options){if(id==='find')$(id).value='';else if(id==='atr')$(id).value='1';else $(id).selectedIndex=0}updateList(true)}
$('notify').onclick=async()=>{
 alerts=!alerts
 $('notify').setAttribute('aria-pressed',alerts)
 $('notify').textContent=alerts?'Alerts on':'Alerts off'
 if(alerts){
  $('events').open=true
  $('toast').textContent=' · Watching new signals in this tab'
  if('Notification' in window&&Notification.permission==='default')try{await Notification.requestPermission()}catch{}
 }else $('toast').textContent=''
}
function transitions(rows){
 const added=[]
 for(const r of rows)for(const s of r.active){
  const key=[r.symbol,s.id,s.status].join(':')
  if(!seen.has(key)&&primed&&alerts)added.push({r,s})
  seen.add(key)
 }
 if(rows.length)primed=true
 if(seen.size>30000)seen=new Set([...seen].slice(-15000))
 if(!added.length)return
 const message=added.length+' new · '+added.slice(0,3).map(({r,s})=>r.symbol+' '+s.status).join(', ')
 $('toast').textContent=' · '+message
 for(const {r,s} of added.slice(0,30)){
  const el=document.createElement('button')
  el.textContent=date(data.now)+' · '+r.symbol+' '+side(s.side)+' '+s.status
  el.onclick=()=>{$('reset').click();symbol=r.symbol;choice=s.id;centered=true;updateList();position();paint();$('detail').scrollIntoView()}
  $('log').prepend(el)
 }
 while($('log').children.length>30)$('log').lastChild.remove()
 if('Notification' in window&&Notification.permission==='granted')try{new Notification('Trading Floor · Paper',{body:message,tag:'crt-watch'})}catch{}
}
let labRequest=0
async function compareLab(){
 const id=++labRequest
 const info=$('labInfo'),summary=$('labCompare'),presets=$('labRows')
 const query=new URLSearchParams({atr:$('labAtr').value,bias:$('labBias').value,zone:$('labZone').value})
 const numeric=x=>x==null?'—':Number(x.toFixed(5)).toString()
 const sample=s=>s.closed+(s.closed&&s.closed<30?'*':'')
 const rate=s=>s.rate==null?'—':s.rate+'%'
 const add=(table,values)=>{
  const row=cell(table,'tr','')
  for(const v of values)cell(row,'td',v)
 }
 const source=$('labSource').value
 if(source!=='forward')query.set('window',source)
 $('labHistory').hidden=true
 info.textContent='Reading recorded setups…'
 summary.replaceChildren()
 presets.replaceChildren()
 $('labCoverage').textContent=''
 try{
  const response=await fetch((source==='forward'?'/lab.json?':'/replay.json?')+query,{cache:'no-store',signal:AbortSignal.timeout(15000)})
  if(!response.ok)throw Error()
  const {all,rules,window:period,periods}=await response.json()
  if(id!==labRequest)return
  const [custom,...singles]=rules
  for(const [label,m] of [['All CRT',all],['Eligible baseline',custom.baseline],['Custom',custom.selected]]){
   add(summary,[label,m.setups,sample(m),rate(m),numeric(m.net),numeric(m.average),numeric(m.drawdown)])
  }
  const historical=source!=='forward'
  if(historical){
   const iso=t=>new Date(t*1000).toISOString().slice(0,16).replace('T',' ')
   $('labHistory').hidden=false
   $('labDates').textContent=iso(period.start)+' to '+iso(period.end)+' UTC (end excluded) · '+period.used+' / '+period.total+' markets · '+Object.entries(period.states).map(([k,n])=>k+' '+n).join(' · ')
   $('labDownload').href='/replay.csv?'+query
   $('labDownload').download='CRT-'+source+'.csv'
   $('labSplit').hidden=!periods.length
   const body=$('labPeriods')
   body.replaceChildren()
   for(const {window:w,rule} of periods){
    const s=rule.selected
    add(body,[iso(w.start).slice(0,10),(w.end-w.start)/86400,numeric(rule.baseline.net),sample(s),rate(s),numeric(s.net),numeric(s.drawdown)])
   }
  }
  info.textContent=(historical?'Historical snapshot · ':'Journal snapshot · '+new Date().toISOString().slice(11,19)+' UTC · ')+(custom.selected.closed<30?'Small sample. Wait for more closed fills before drawing conclusions.':'Compare sample sizes alongside returns.')
  $('labCoverage').textContent=custom.selected.setups+' of '+custom.baseline.setups+' eligible setups matched · '+custom.missing+' missing required data.'
  for(const {label,baseline:b,selected:s,missing} of singles){
   const delta=s.average==null||b.average==null?null:s.average-b.average
   add(presets,[label,s.setups+' / '+b.setups,missing,sample(s),rate(s),numeric(s.net),numeric(b.net),numeric(delta)])
  }
 }catch{
  if(id===labRequest)info.textContent='Comparison unavailable. Check the filters and connection, then press Compare.'
 }
}
$('labPanel').ontoggle=()=>{if($('labPanel').open)compareLab()}
$('labForm').onsubmit=e=>{e.preventDefault();compareLab()}
$('labForm').oninput=()=>{
 ++labRequest
 $('labHistory').hidden=true
 $('labRows').replaceChildren()
 $('labInfo').textContent='Filters changed. Press Compare to update the results.'
 $('labCompare').replaceChildren()
 $('labCoverage').textContent=''
}
function showProfit(){
 const p=data?.health?.journal?.profit
 if(!p)return
 const v=p[$('profitBasis').value],a=p.assumptions
 const display=x=>Number(x.toFixed(5))+'R'
 $('profitTitle').textContent=v.count?display(v.net)+' estimated net · '+display(v.drawdown)+' max drawdown':'Waiting for the first TP or SL'
 $('profitSample').textContent=p.fills.count+' distinct fills · '+p.setups.count+' closed setups'
 $('assumptions').textContent='Estimated per side: '+a.fee_bps+' bps fee and '+a.slippage_bps+' bps slippage. Funding: '+a.funding_bps_8h+' bps per 8h, prorated. Positive rates charge longs and credit shorts. Distinct fills combine matching pair, side, fill candle and levels. Each fill risks 1R. Drawdown uses closed results only.'
 const box=$('profitNumbers'),svg=$('equity')
 box.replaceChildren()
 svg.replaceChildren()
 svg.style.display=v.count?'block':'none'
 $('costDetail').textContent=''
 if(!v.count)return
 for(const [label,value] of [['Gross',display(v.gross)],['Estimated net',display(v.net)],['Average net',display(v.average)],['Max drawdown',display(v.drawdown)],['Positive after costs',v.positive+' / '+v.count]]){
  const el=cell(box,'div','')
  cell(el,'small',label)
  cell(el,'b',value)
 }
 $('costDetail').textContent='Fees '+display(v.feeR)+' · Slippage '+display(v.slippageR)+' · Funding '+display(v.fundingR)+' (negative is a credit)'
 const values=[0,...v.curve.map(point=>point[1])]
 const hi=Math.max(...values),lo=Math.min(...values)
 const y=n=>hi===lo?60:12+88*(hi-n)/(hi-lo)
 function shape(tag,attrs,label=''){
  const el=document.createElementNS('http://www.w3.org/2000/svg',tag)
  for(const [k,val] of Object.entries(attrs))el.setAttribute(k,val)
  el.textContent=label
  svg.append(el)
 }
 for(const n of hi===lo?[hi]:[hi,lo]){
  shape('text',{x:2,y:y(n)+5,fill:'#a9bfd5','font-size':12},Number(n.toPrecision(4))+'R')
 }
 shape('line',{x1:76,x2:632,y1:y(0),y2:y(0),stroke:'#7991ae','stroke-dasharray':'5 5'})
 shape('polyline',{points:values.map((n,i)=>(76+i*556/(values.length-1))+','+y(n)).join(' '),stroke:v.net<0?'#ff807f':'#47e2bc','stroke-width':2.5,fill:'none'})
 shape('text',{x:6,y:124,fill:'#a9bfd5','font-size':13},'Net R by close · UTC · '+date(v.curve[0][0])+' to '+date(v.curve.at(-1)[0]))
}
$('profitBasis').onchange=showProfit
function performanceTable(){
 const j=data?.health?.journal
 if(!j?.groups)return
 const dim=$('dimension').value,filter=$('pairFilter')
 filter.hidden=dim!=='pair'
 $('groupLabel').textContent=$('dimension').selectedOptions[0].textContent
 const list=$('perfBody')
 list.replaceChildren()
 const rows=j.groups[dim].filter(r=>dim!=='pair'||r.label.includes(filter.value.trim().toUpperCase()))
 for(const r of rows){
  const tr=cell(list,'tr','')
  cell(tr,'td',r.label)
  for(const n of [r.total,r.closed+(r.closed>0&&r.closed<30?'*':''),r.TP,r.SL,r.rate==null?'—':r.rate+'%'])cell(tr,'td',n)
  for(const x of [r.closed?r.gross:null,r.average,r.net])cell(tr,'td',fmt(x),x>0?'up':x<0?'down':'')
 }
 $('emptyPerf').textContent=rows.length?'':j.groups.pair.length?'No pairs match this search.':'Waiting for the first Ready setup.'
 $('perfCount').textContent=j.groups.pair.length+' pairs · '+((j.counts.TP||0)+(j.counts.SL||0))+' closed'
}
$('dimension').onchange=performanceTable
$('pairFilter').oninput=performanceTable
let lastJournal=''
function showJournal({journal:j,discord,completed,discord_at,discord_queue,discord_dropped}){
 const token=[completed,discord_at,discord,discord_queue,discord_dropped].join('|')
 if(!j||lastJournal===token)return
 lastJournal=token
 showProfit()
 performanceTable()
 const c=j.counts,w=c.TP||0,l=c.SL||0
 $('paperTitle').textContent='Paper journal · '+(w+l)+' resolved · '+(j.rate==null?'Win rate pending':j.rate+'% wins')+' · '+j.gross+'R gross'
 $('paperStats').textContent=['Ready','Open','TP','SL','Expired','Ambiguous','Gap'].map(k=>k+' '+(c[k]||0)).join(' · ')+' · Stale '+j.stale+' · Discord '+discord+(discord_at?' '+date(discord_at)+' UTC':'')+(discord_dropped?' · Skipped '+discord_dropped:'')
 $('paperNote').textContent='All pairs since '+date(j.start)+' UTC · TP ÷ (TP + SL) · Before costs · Latest 50 updates'
 const list=$('paperRows')
 list.replaceChildren()
 if(!j.recent.length)list.textContent='Waiting for the first new Ready setup.'
 for(const t of j.recent){
  const v=t.levels
  cell(list,'div',[date(t.updated),t.symbol,side(t.side),t.status,'Entry '+fmt(v.entry),'SL '+fmt(v.sl),'TP1 '+fmt(v.tp),v.tp2==null?'':'TP2 '+fmt(v.tp2),t.first_target?'First target '+t.first_target:'',t.tp2_hit?'TP2 touched '+date(t.tp2_hit)+' UTC':'',t.R==null?'':fmt(t.R)+'R'].filter(Boolean).join(' · '),t.status==='TP'?'up':t.status==='SL'?'down':'')
 }
}
let lastScan=0
function showScanner(h,rows,now){
 const s=h.timing||{count:0,recent:[]}
 const stale=rows.filter(r=>r.asof&&!r.error&&now-r.asof>=600).length
 const unavailable=rows.filter(r=>r.error||!r.asof).length
 const running=h.started&&h.started>(h.completed||0)
 const elapsed=running?Math.max(0,now-h.started):0
 const latest=s.recent[0]
 const state=$('scanState')
 state.className=elapsed>300||latest?.[1]>300||stale?'down':''
 state.textContent=[running?elapsed+'s elapsed':'Between scans',latest?'Last '+latest[1]+'s':'First scan pending',stale+' stale',unavailable+' unavailable'].join(' · ')
 $('scanStats').textContent=s.count?s.count+' scans · Average '+s.mean+'s · 95th percentile '+s.p95+'s · '+s.over+' over target':'Timing history starts after the first scan.'
 $('deliveryStats').textContent=['Discord '+(h.discord||'Off'),h.discord_at?date(h.discord_at)+' UTC':'', (h.discord_queue||0)+' queued',(h.discord_sent||0)+' batches sent',(h.discord_dropped||0)+' skipped'].filter(Boolean).join(' · ')
 if(!latest||lastScan===latest[0])return
 lastScan=latest[0]
 const list=$('scanRows')
 list.replaceChildren()
 for(const [end,secs,cpu,n,errors] of s.recent){
  const tr=cell(list,'tr','')
  cell(tr,'td',date(end))
  cell(tr,'td',secs+'s',secs>300?'down':'up')
  for(const value of [cpu+'s',n,errors])cell(tr,'td',value)
 }
}
let timelineOffset=0,timelineVersion=0,timelineTimer
async function loadTimeline(){
 if(!$('timelinePanel').open)return
 const version=++timelineVersion
 const symbol=$('timelineSymbol').value.trim().toUpperCase().replace('/','_')
 const phase=$('timelinePhase').value
 const info=$('timelineInfo'),list=$('timelineRows')
 const query=new URLSearchParams({symbol,phase,offset:timelineOffset})
 try{
  const response=await fetch((dailyMode?'/daily/timeline.json?':'/timeline.json?')+query,{signal:AbortSignal.timeout(8000)})
  if(!response.ok)throw Error()
  const {items,more}=await response.json()
  if(version!==timelineVersion)return
  $('timelinePrev').disabled=!timelineOffset
  $('timelineNext').disabled=!more
  info.textContent=items.length?'Trades '+(timelineOffset+1)+'–'+(timelineOffset+items.length)+' · UTC · Discord status is for the latest update':'No matching setups.'
  list.replaceChildren()
  for(const t of items){
   const box=cell(list,'div','')
   box.style.cssText='padding:12px 0;border-bottom:1px solid var(--stroke);line-height:1.7'
   cell(box,'strong',t.symbol+' · '+side(t.side)+' · '+t.status+(t.result==null?'':' · '+fmt(t.result)+'R'),t.status==='SL'?'down':t.status==='TP'?'up':'')
   cell(box,'div',t.stages.map(([label,when])=>label+' '+date(when)).join(' → '))
   if(t.costs){
    const c=t.costs
    cell(box,'div','Est. net '+fmt(c.netR)+'R · Fees '+fmt(c.feeR)+'R · Slippage '+fmt(c.slippageR)+'R · Funding '+fmt(c.fundingR)+'R',c.netR<0?'down':'up')
   }
   const lv=t.levels
   cell(box,'div','Entry '+fmt(lv.entry)+' · SL '+fmt(lv.sl)+' · TP1 '+fmt(lv.tp)+(lv.tp2==null?'':' · TP2 '+fmt(lv.tp2)),'muted')
   if(t.first_target||t.tp2_hit)cell(box,'div',[t.first_target?'First target '+t.first_target:'',t.tp2_hit?'TP2 touched '+date(t.tp2_hit)+' UTC':''].filter(Boolean).join(' · '),'muted')
   cell(box,'span','Discord · '+t.delivery+'  ')
   for(const [label,url] of [['First alert',t.root],['Last sent',t.latest===t.root?null:t.latest]]){
    if(!url)continue
    const link=cell(box,'a',label,'up')
    link.style.marginLeft='12px'
    link.href=url;link.target='_blank';link.rel='noopener noreferrer'
   }
  }
 }catch{
  if(version===timelineVersion){
   list.replaceChildren()
   info.textContent='Timeline unavailable. Check the pair name or connection.'
  }
 }
}
function resetTimeline(){
 ++timelineVersion
 timelineOffset=0
 clearTimeout(timelineTimer)
 timelineTimer=setTimeout(loadTimeline,250)
}
$('timelinePanel').ontoggle=loadTimeline
$('timelineSymbol').oninput=resetTimeline
$('timelinePhase').onchange=resetTimeline
$('timelinePrev').onclick=()=>{timelineOffset=Math.max(0,timelineOffset-25);loadTimeline()}
$('timelineNext').onclick=()=>{timelineOffset+=25;loadTimeline()}
setInterval(loadTimeline,15000)
async function poll(){
 try{
  const res=await fetch('/market.json',{cache:'no-store',signal:AbortSignal.timeout(12000)})
  if(!res.ok)throw Error()
  const raw=await res.json()
  data=dailyMode?{...raw,rows:raw.rows.map(r=>({...r,...r.daily,
    symbol:r.symbol,price:r.price,tick:r.tick,asof:r.asof,
    active:r.daily?.active||[],error:r.daily?.error,sweep:r.daily?.sweep})),
    health:{...raw.health,journal:raw.health.daily_journal,failures:raw.health.daily_unavailable}}:raw
  const {now,rows,stream,health}=data,live=stream.connected&&now-stream.last<25
  $('health').textContent=(live?'● Stream online':'Stream waiting')+' · '+(health.done||0)+'/'+rows.length+' scanned · '+new Date(now*1000).toISOString().slice(11,19)+' UTC'
  $('warn').textContent=[!live?'Ticks may be stale.':'',health.discovery_error?'Using last saved market list.':''].filter(Boolean).join(' ')
  const good=rows.filter(valid)
  $('totals').replaceChildren()
  const closed=health.journal?.counts||{}
  for(const [label,count] of [['Contracts',rows.length],['Scannable',good.length],['Single sweeps',good.filter(r=>['High','Low'].includes(r.sweep)).length],...['Confirmed','Ready','Open'].map(k=>[k,good.filter(r=>r.active.some(s=>s.status===k)).length]),['TP',closed.TP||0],['SL',closed.SL||0]]){
   const el=cell($('totals'),'div','');cell(el,'small',label);cell(el,'b',count,label==='Ready'||label==='TP'?'up':label==='SL'?'down':'')
  }
  if(lastPoll&&now-lastPoll>30)primed=false
  showScanner(health,rows,now)
  showJournal(health)
  lastPoll=now;transitions(good);updateList()
 }catch(e){$('health').textContent='Disconnected';$('warn').textContent='Snapshot unavailable. Displayed values are stale.';console.error(e)}
 finally{setTimeout(poll,5000)}
}
poll()
