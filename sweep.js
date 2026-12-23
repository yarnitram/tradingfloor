const $=id=>document.getElementById(id)
const number=value=>value==null?'—':Number(value).toLocaleString('en-US',{maximumSignificantDigits:8})
const date=value=>value?new Date(value*1000).toISOString().slice(5,16).replace('T',' ')+' UTC':'—'
const cell=(row,value,cls)=>{const td=document.createElement('td');td.textContent=value; if(cls)td.className=cls;row.append(td)}
let latest=null
let selected=null
const chartCache=new Map()
let listed=[]
let listedCount=0
let searchSequence=0

function render(page){
 latest=page
 const j=page.journal
 if(!j)return
 const c=j.counts||{},wins=c.TP||0,losses=c.SL||0
 const total=Object.values(c).reduce((a,b)=>a+b,0)
 for(const [id,value] of Object.entries({setups:total,ready:c.Ready||0,open:c.Open||0,
   resolved:wins+' / '+losses,rate:wins+losses?number(100*wins/(wins+losses))+'%':'—',
   net:j.profit?.setups?.net==null?'—':number(j.profit.setups.net)+'R'}))$(id).textContent=value
 const age=page.completed?Math.max(0,page.now-page.completed):null
 const status=$('status')
 status.textContent=page.completed?('Last full scan '+date(page.completed)+' · '+page.scanned+' pairs · '+page.failures+' unavailable'):'First scan in progress · '+(page.scanned||0)+' pairs checked'
 status.className='status '+(age!=null&&age<600?'good':age!=null&&age>=600?'bad':'')
 const frames=$('frames');frames.replaceChildren()
 $('scanCoverage').textContent=page.scan_pairs==null?'Scanning all discovered futures across 1H, 2H and 4H.':
   'Last full search: '+number(page.scan_pairs)+' futures pairs checked on every timeframe. Zero matches means the rules found no qualifying setup in the cached window.'
 for(const f of page.frames||[]){
  const row=document.createElement('tr'),w=f.TP||0,l=f.SL||0
  for(const value of [f.frame.toUpperCase(),page.matches?.[f.frame]??'—',['Ready','Open','TP','SL','Expired','Ambiguous','Gap'].reduce((n,k)=>n+(f[k]||0),0),
    f.Ready||0,f.Open||0,w,l,f.Expired||0,w+l?number(100*w/(w+l))+'%':'—',number(f.gross),number(f.net)])cell(row,value)
  frames.append(row)
 }
 showTrades()
}

function drawTrades(entries,total){
 listed=entries;listedCount=total
 const list=$('trades');list.replaceChildren()
 for(const t of entries){
  const row=document.createElement('tr'),v=t.levels||{},s=t.signal||{}
  row.tabIndex=0
  row.setAttribute('aria-selected',String(selected?.id===t.id&&selected?.symbol===t.symbol))
  row.addEventListener('click',()=>selectSetup(t))
  row.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();selectSetup(t)}})
  for(const value of [date(t.updated),t.symbol,t.frame?.toUpperCase()||'—',t.side===1?'Long':'Short',t.status,
    number(s.point_a),number(s.old),number(s.broken),number(v.entry),number(v.sl),number(v.tp),t.R==null?'—':number(t.R)+'R'])
    cell(row,value,value===t.status&&t.status==='TP'?'up':value===t.status&&t.status==='SL'?'down':'')
  list.append(row)
 }
 $('coverage').textContent=entries.length+' shown · '+number(total)+' matching journal setups'
 $('empty').hidden=entries.length>0
 $('empty').textContent='No paper setups match these filters yet.'
}
async function showTrades(){
 const sequence=++searchSequence
 const params=new URLSearchParams({q:$('search').value.trim(),frame:$('frame').value,status:$('phase').value})
 try{
  const response=await fetch('/sweep/trades.json?'+params,{cache:'no-store'})
  if(!response.ok)throw Error('Journal search unavailable')
  const page=await response.json()
  if(sequence===searchSequence)drawTrades(page.rows,page.count)
 }catch(error){
  if(sequence===searchSequence){
   drawTrades([],0)
   $('coverage').textContent='Journal search unavailable · retrying'
   $('empty').textContent='Could not load journal results. The next refresh will retry.'
  }
 }
}
for(const id of ['search','frame','phase'])$(id).addEventListener('input',showTrades)

async function selectSetup(trade){
 selected=trade
 $('setupPanel').hidden=false
 $('setupTitle').textContent=trade.symbol+' · '+trade.frame.toUpperCase()+' · '+(trade.side===1?'Long':'Short')+' · '+trade.status
 $('setupMeta').textContent='Point A '+number(trade.signal?.point_a)+' · Old swing '+number(trade.signal?.old)+' · CHoCH '+number(trade.signal?.broken)+' · Entry '+number(trade.levels.entry)+' · SL '+number(trade.levels.sl)+' · TP '+number(trade.levels.tp)
 drawTrades(listed,listedCount)
 try{
  if(!chartCache.has(trade.symbol)||Date.now()-chartCache.get(trade.symbol).fetched>60000){
   const response=await fetch('/bars/'+encodeURIComponent(trade.symbol)+'/5m',{cache:'no-store'})
   if(!response.ok)throw Error('Candles unavailable')
   chartCache.set(trade.symbol,{bars:(await response.json()).bars,fetched:Date.now()})
  }
  if(selected===trade)drawChart(trade,chartCache.get(trade.symbol).bars)
 }catch(error){$('setupMeta').textContent+=' · Cached candles unavailable';$('setupChart').getContext('2d').clearRect(0,0,$('setupChart').width,$('setupChart').height)}
}

function drawChart(trade,all){
 all=all.filter(b=>b[0]+300<=Date.now()/1000)
 const canvas=$('setupChart'),width=Math.max(300,canvas.clientWidth),height=560,dpr=window.devicePixelRatio||1
 canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr)
 const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr)
 const note=$('chartNote')
 const ready=all.findIndex(b=>b[0]>=trade.ready-300)
 if(ready<0||all[0]?.[0]>trade.ready-300){
  note.textContent='Setup candles have rolled out of the 5m cache.'
  ctx.fillStyle='#a9bfd5';ctx.font='14px system-ui';ctx.fillText(note.textContent,20,42)
  return
 }
 const full=$('chartView').value==='full'
 const first=all.findIndex(b=>b[0]>=trade.start)
 const from=full?Math.max(0,first-12):Math.max(0,ready-68)
 const bars=all.slice(from,Math.min(all.length,ready+33))
 if(!bars.length)return
 note.textContent=(full?'Full setup':'CHoCH zoom')+' · '+bars.length+' closed 5m candles'+
  (bars[0][0]>trade.start?' · Point A candle is earlier than this view':'')
 const compact=width<650,left=compact?30:46,right=width-(compact?116:174),top=36,bottom=height-46
 const candleRight=left+(right-left)*.78
 const signal=trade.signal||{},lv=trade.levels||{}
 const levels=[['SL',lv.sl,'#ff817c'],['POINT A',signal.point_a,'#f9c45e'],
  ['OLD SWING',signal.old,'#9aabc0'],['CHoCH',signal.broken,'#8db6ff'],
  ['ENTRY',lv.entry,'#4fe0bc'],['TP',lv.tp,'#4fe0bc']].filter(item=>Number.isFinite(item[1]))
 const values=bars.flatMap(b=>[b[2],b[3]]).concat(levels.map(item=>item[1]))
 const lo=Math.min(...values),hi=Math.max(...values),padding=(hi-lo||1)*.06
 const y=p=>bottom-(p-(lo-padding))/(hi-lo+2*padding)*(bottom-top)
 const x=i=>left+(i+.5)*(candleRight-left)/bars.length
 const indexAt=t=>Math.max(0,Math.min(bars.length-1,bars.findIndex(b=>b[0]>=t)))
 const readyIndex=indexAt(trade.ready-300)
 const boxLeft=Math.min(right-18,Math.max(left+18,x(readyIndex)+4))
 ctx.strokeStyle='#24384b';ctx.lineWidth=1
 for(let i=0;i<6;i++){
  const yy=top+i*(bottom-top)/5
  ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke()
 }
 // Risk/reward zones are drawn behind the actual candles.
 if(Number.isFinite(lv.entry)&&Number.isFinite(lv.sl)&&Number.isFinite(lv.tp)){
  for(const [end,color,outline] of [[lv.sl,'rgba(255,95,98,.23)','#b45159'],[lv.tp,'rgba(42,195,151,.20)','#2d8a76']]){
   const yy=Math.min(y(lv.entry),y(end)),hh=Math.abs(y(lv.entry)-y(end))
   ctx.fillStyle=color;ctx.fillRect(boxLeft,yy,right-boxLeft,hh)
   ctx.strokeStyle=outline;ctx.strokeRect(boxLeft,yy,right-boxLeft,hh)
  }
 }
 const lineStart={
  'POINT A':signal.point_a_time??trade.start,
  'OLD SWING':signal.old_time??trade.start,
  'CHoCH':signal.broken_time??trade.start
 }
 for(const [name,value,color] of levels){
  const yy=y(value)
  ctx.strokeStyle=color;ctx.lineWidth=name==='CHoCH'?2:1.5
  ctx.setLineDash(name==='CHoCH'||name==='OLD SWING'?[]:[5,4])
  ctx.beginPath();ctx.moveTo(lineStart[name]==null?boxLeft:x(indexAt(lineStart[name])),yy);ctx.lineTo(right,yy);ctx.stroke()
 }
 ctx.setLineDash([])
 for(const [name,time,color] of [['A',signal.point_a_time??trade.start,'#f9c45e'],
                                   ['CHoCH',signal.choch_time??trade.ready-300,'#8db6ff']]){
  if(time<bars[0][0]||time>bars.at(-1)[0])continue
  const xx=x(indexAt(time))
  ctx.strokeStyle=color;ctx.lineWidth=1.3;ctx.setLineDash([3,4])
  ctx.beginPath();ctx.moveTo(xx,top);ctx.lineTo(xx,bottom);ctx.stroke();ctx.setLineDash([])
  ctx.fillStyle=color;ctx.font='bold 11px system-ui';ctx.fillText(name,Math.min(xx+4,right-45),top+14)
 }
 const candleWidth=Math.max(2,Math.min(11,(candleRight-left)/bars.length*.67))
 for(let i=0;i<bars.length;i++){
  const b=bars[i],shade=b[4]>=b[1]?'#36c9ae':'#f06568',xx=x(i)
  ctx.strokeStyle=shade;ctx.fillStyle=shade;ctx.lineWidth=1.4
  ctx.beginPath();ctx.moveTo(xx,y(b[2]));ctx.lineTo(xx,y(b[3]));ctx.stroke()
  const a=y(Math.max(b[1],b[4])),z=y(Math.min(b[1],b[4]))
  ctx.fillRect(xx-candleWidth/2,a,candleWidth,Math.max(2,z-a))
 }
 const labels=levels.map(([name,value,color])=>({name,value,color,actual:y(value)})).sort((a,b)=>a.actual-b.actual)
 let previous=top-22
 for(let i=0;i<labels.length;i++){
  const label=labels[i]
  label.position=Math.min(bottom-(labels.length-i-1)*22,Math.max(label.actual,previous+22))
  previous=label.position
  ctx.fillStyle=label.color;ctx.font='bold 11px system-ui'
  ctx.fillText(label.name+' '+number(label.value),right+7,label.position+4)
  if(Math.abs(label.position-label.actual)>3){
   ctx.strokeStyle=label.color;ctx.lineWidth=1
   ctx.beginPath();ctx.moveTo(right,label.actual);ctx.lineTo(right+5,label.position);ctx.stroke()
  }
 }
 ctx.fillStyle='#9bb1c7';ctx.font='11px system-ui'
 ctx.fillText(date(bars[0][0]),left,height-12)
 ctx.fillText(date(bars.at(-1)[0]),Math.max(left,candleRight-125),height-12)
}
 $('chartView').addEventListener('change',()=>{if(selected&&chartCache.has(selected.symbol))drawChart(selected,chartCache.get(selected.symbol).bars)})
window.addEventListener('resize',()=>{if(selected&&chartCache.has(selected.symbol))drawChart(selected,chartCache.get(selected.symbol).bars)})

async function refresh(){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000)
 try{
  const response=await fetch('/sweep.json',{cache:'no-store',signal:controller.signal})
  if(!response.ok)throw Error('Dashboard data unavailable')
  render(await response.json())
 }catch(error){$('status').textContent='Connection interrupted · retrying';$('status').className='status bad'}
 finally{clearTimeout(timer);setTimeout(refresh,15000)}
}
refresh()
