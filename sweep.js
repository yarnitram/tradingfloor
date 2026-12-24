const $=id=>document.getElementById(id)
const darkPage=window.DARK_LTF?'ltf':'sweep'
const number=value=>value==null?'—':Number(value).toLocaleString('en-US',{maximumSignificantDigits:8})
const date=value=>value?new Date(value*1000).toISOString().slice(5,16).replace('T',' ')+' UTC':'—'
const cell=(row,value,cls)=>{const td=document.createElement('td');td.textContent=value; if(cls)td.className=cls;row.append(td)}
let latest=null
let selected=null
const chartCache=new Map()
const frameSeconds={'3m':180,'5m':300,'15m':900,'30m':1800,'1h':3600,'2h':7200,'4h':14400}
function chartBars(source,frame){
 const step=frameSeconds[frame],now=Date.now()/1000
 const closed=source.filter(b=>b[0]+(frame==='2h'?3600:step)<=now)
 if(frame!=='2h')return closed
 const pairs=[]
 for(let i=0;i<closed.length-1;i++){
  const first=closed[i],second=closed[i+1]
  if(first[0]%step===0&&second[0]===first[0]+3600){
   pairs.push([first[0],first[1],Math.max(first[2],second[2]),Math.min(first[3],second[3]),second[4]])
   i++
  }
 }
 return pairs.filter(b=>b[0]+step<=now)
}
function structureSwings(bars){
 const width=5,pivots=[]
 for(let i=width;i<bars.length-width;i++){
  const window=bars.slice(i-width,i+width+1),bar=bars[i]
  const high=window.every((b,j)=>j===width||bar[2]>b[2])
  const low=window.every((b,j)=>j===width||bar[3]<b[3])
  if(high&&low)continue // Intracandle order is unknown; avoid a vertical path segment.
  if(high)pivots.push({index:i,side:'high',price:bar[2]})
  if(low)pivots.push({index:i,side:'low',price:bar[3]})
 }
 const path=[]
 for(const pivot of pivots){
  const last=path.at(-1)
  if(last?.side===pivot.side){
   if((pivot.side==='high'&&pivot.price>last.price)||(pivot.side==='low'&&pivot.price<last.price))path[path.length-1]=pivot
  }else path.push(pivot)
 }
 let high=null,low=null
 return path.map(pivot=>{
  const previous=pivot.side==='high'?high:low
  pivot.label=previous==null||pivot.price===previous?(pivot.side==='high'?'H':'L'):
   pivot.side==='high'?(pivot.price>previous?'HH':'LH'):(pivot.price>previous?'HL':'LL')
  if(pivot.side==='high')high=pivot.price;else low=pivot.price
  return pivot
 })
}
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
 $('scanCoverage').textContent=page.scan_pairs==null?('Scanning all discovered futures across '+
   (window.DARK_LTF?'3M, 5M, 15M and 30M.':'1H, 2H and 4H.')):
   'Last full search: '+number(page.scan_pairs)+' futures pairs checked on every timeframe.'+
   (window.DARK_LTF&&page.available?' 3M candles available for '+number(page.available['3m'])+' pairs.':'')+
   ' Zero matches means the rules found no qualifying setup in the cached window.'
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
  const response=await fetch('/'+darkPage+'/trades.json?'+params,{cache:'no-store'})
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
 $('setupMeta').textContent='Point A '+number(trade.signal?.point_a)+' · BOS/IDM '+number(trade.signal?.old)+' · CHoCH '+number(trade.signal?.broken)+' · Entry '+number(trade.levels.entry)+' · SL '+number(trade.levels.sl)+' · TP '+number(trade.levels.tp)
 drawTrades(listed,listedCount)
 try{
  const key=trade.symbol+':'+trade.frame,sourceFrame=trade.frame==='2h'?'1h':trade.frame
  if(!chartCache.has(key)||Date.now()-chartCache.get(key).fetched>60000){
   const response=await fetch('/bars/'+encodeURIComponent(trade.symbol)+'/'+sourceFrame,{cache:'no-store'})
   if(!response.ok)throw Error('Candles unavailable')
   chartCache.set(key,{bars:chartBars((await response.json()).bars,trade.frame),fetched:Date.now()})
  }
  if(selected===trade)drawChart(trade,chartCache.get(key).bars)
 }catch(error){$('setupMeta').textContent+=' · Cached candles unavailable';$('setupChart').getContext('2d').clearRect(0,0,$('setupChart').width,$('setupChart').height)}
}

function drawChart(trade,all){
 const step=frameSeconds[trade.frame]
 all=all.filter(b=>b[0]+step<=Date.now()/1000)
 const canvas=$('setupChart'),width=Math.max(300,canvas.clientWidth),height=560,dpr=window.devicePixelRatio||1
 canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr)
 const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr)
 const note=$('chartNote')
 const chochTime=Math.floor((trade.signal?.choch_time??trade.ready-step)/step)*step
 const chochMatch=all.findIndex(b=>b[0]>=chochTime)
 const choch=chochMatch<0?all.length-1:chochMatch
 if(choch<0||all[0]?.[0]>chochTime){
  note.textContent='Setup candles have rolled out of the '+trade.frame.toUpperCase()+' cache.'
  ctx.fillStyle='#a9bfd5';ctx.font='14px system-ui';ctx.fillText(note.textContent,20,42)
  return
 }
 const full=$('chartView').value==='full'
 const first=all.findIndex(b=>b[0]>=trade.start)
 const contextCandles=width<650?60:90
 const from=full?Math.max(0,(first<0?0:first)-8):Math.max(0,choch-contextCandles)
 const bars=all.slice(from,Math.min(all.length,choch+17))
 if(!bars.length)return
 note.textContent=(full?'Full setup':'Structure context')+' · '+bars.length+' closed '+trade.frame.toUpperCase()+' candles'+
  (chochMatch<0?' · CHoCH candle not yet in the closed cache':'')+
  (bars[0][0]>trade.start?' · Point A candle is earlier than this view':'')
 const compact=width<650,left=compact?30:46,right=width-(compact?116:174),top=36,bottom=height-46
 const candleRight=left+(right-left)*.78
 const signal=trade.signal||{},lv=trade.levels||{}
 const reference=Number.isFinite(signal.point_a)&&Number.isFinite(signal.broken)?
  signal.broken+.618*(signal.point_a-signal.broken):null
 const levels=[['SL',lv.sl,'#ff817c'],['POINT A · 1',signal.point_a,'#dce9ff'],
  ['BOS/IDM',signal.old,'#f9c45e'],['CHoCH · 0',signal.broken,'#f9c45e'],
  ['0.618',reference,'#dce9ff'],['ENTRY · 0.382',lv.entry,'#4fe0bc'],
  ['TP',lv.tp,'#4fe0bc']].filter(item=>Number.isFinite(item[1]))
 const values=bars.flatMap(b=>[b[2],b[3]]).concat(levels.map(item=>item[1]))
 const lo=Math.min(...values),hi=Math.max(...values),padding=(hi-lo||1)*.06
 const y=p=>bottom-(p-(lo-padding))/(hi-lo+2*padding)*(bottom-top)
 const x=i=>left+(i+.5)*(candleRight-left)/bars.length
 const indexAt=t=>Math.max(0,Math.min(bars.length-1,bars.findIndex(b=>b[0]>=t)))
 const chochIndex=indexAt(chochTime)
 const boxLeft=Math.min(right-18,Math.max(left+18,x(chochIndex)+(candleRight-left)/bars.length/2))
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
 const visibleSwings=structureSwings(all).filter(p=>p.index>=from&&p.index<from+bars.length)
 if(visibleSwings.length){
  ctx.strokeStyle='#3186ff';ctx.lineWidth=2;ctx.setLineDash([])
  ctx.beginPath()
  visibleSwings.forEach((p,i)=>{const xx=x(p.index-from),yy=y(p.price);if(i)ctx.lineTo(xx,yy);else ctx.moveTo(xx,yy)})
  ctx.stroke()
  for(const p of visibleSwings){
   const xx=x(p.index-from),yy=y(p.price),high=p.side==='high'
   ctx.fillStyle=high?'#f9c45e':'#67ddc4'
   ctx.beginPath();ctx.arc(xx,yy,3.5,0,Math.PI*2);ctx.fill()
   ctx.font='bold 11px system-ui';ctx.textAlign='center'
   ctx.fillText(p.label,xx,Math.max(top+12,Math.min(bottom-7,yy+(high?-9:16))))
  }
  ctx.textAlign='start'
 }
 if(Number.isFinite(signal.point_a)&&Number.isFinite(signal.broken)){
  const aTime=signal.point_a_time??trade.start,cTime=signal.choch_time??trade.ready-step
  if(aTime>=bars[0][0]&&cTime<=bars.at(-1)[0]){
   const aIndex=indexAt(aTime),cIndex=indexAt(cTime),prior=visibleSwings.filter(p=>p.index-from<aIndex).at(-1)
   ctx.strokeStyle='#3186ff';ctx.lineWidth=2;ctx.setLineDash([]);ctx.beginPath()
   if(prior)ctx.moveTo(x(prior.index-from),y(prior.price));else ctx.moveTo(x(aIndex),y(signal.point_a))
   ctx.lineTo(x(aIndex),y(signal.point_a));ctx.lineTo(x(cIndex),y(signal.broken));ctx.stroke()
   ctx.fillStyle='#3186ff'
   for(const [xx,yy] of [[x(aIndex),y(signal.point_a)],[x(cIndex),y(signal.broken)]]){
    ctx.beginPath();ctx.arc(xx,yy,3.5,0,Math.PI*2);ctx.fill()
   }
  }
 }
 const lineStart={
  'POINT A · 1':signal.point_a_time??trade.start,
  'BOS/IDM':signal.old_time??trade.start,
  'CHoCH · 0':signal.broken_time??trade.start
 }
 for(const [name,value,color] of levels){
  const yy=y(value)
  ctx.strokeStyle=color;ctx.lineWidth=name==='CHoCH · 0'||name==='BOS/IDM'?2:1.5
  ctx.setLineDash(name==='CHoCH · 0'||name==='BOS/IDM'?[7,5]:[5,4])
  ctx.beginPath();ctx.moveTo(lineStart[name]==null?boxLeft:x(indexAt(lineStart[name])),yy);ctx.lineTo(right,yy);ctx.stroke()
 }
 ctx.setLineDash([])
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
 $('chartView').addEventListener('change',()=>{const key=selected?.symbol+':'+selected?.frame;if(selected&&chartCache.has(key))drawChart(selected,chartCache.get(key).bars)})
window.addEventListener('resize',()=>{const key=selected?.symbol+':'+selected?.frame;if(selected&&chartCache.has(key))drawChart(selected,chartCache.get(key).bars)})

async function refresh(){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000)
 try{
  const response=await fetch('/'+darkPage+'.json',{cache:'no-store',signal:controller.signal})
  if(!response.ok)throw Error('Dashboard data unavailable')
  render(await response.json())
 }catch(error){$('status').textContent='Connection interrupted · retrying';$('status').className='status bad'}
 finally{clearTimeout(timer);setTimeout(refresh,15000)}
}
refresh()
