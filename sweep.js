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
 const canvas=$('setupChart'),width=Math.max(420,canvas.clientWidth),height=460,dpr=window.devicePixelRatio||1
 canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr)
 const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr)
 const first=all.findIndex(b=>b[0]>=trade.start)
 const ready=all.findIndex(b=>b[0]>=trade.ready-300)
 if(first<0||ready<0||all[0][0]>trade.start){
  $('setupMeta').textContent+=' · Setup candles have rolled out of the 5m cache'
  ctx.fillStyle='#a9bfd5';ctx.font='14px system-ui';ctx.fillText('Setup candles are no longer in the 5m cache.',20,40)
  return
 }
 const bars=all.slice(Math.max(0,first-12),Math.min(all.length,ready+37))
 if(!bars.length)return
 const left=24,right=width-128,top=24,bottom=height-38
 const levels=[['POINT A',trade.signal.point_a,'#f9c45e'],['OLD SWING',trade.signal.old,'#829bb3'],
  ['CHoCH',trade.signal.broken,'#8db6ff'],
  ['ENTRY',trade.levels.entry,'#4fe0bc'],['SL',trade.levels.sl,'#ff8c89'],['TP',trade.levels.tp,'#4fe0bc']]
 const values=bars.flatMap(b=>[b[2],b[3]]).concat(levels.map(x=>x[1]))
 const lo=Math.min(...values),hi=Math.max(...values),padding=(hi-lo||1)*.06
 const y=p=>bottom-(p-(lo-padding))/(hi-lo+2*padding)*(bottom-top)
 const x=i=>left+(i+.5)*(right-left)/bars.length
 ctx.strokeStyle='#22384b';ctx.lineWidth=1
 for(let i=0;i<5;i++){const yy=top+i*(bottom-top)/4;ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke()}
 const markers=[['POINT A',trade.signal?.point_a_time??trade.start,'#f9c45e'],
   ['CHoCH',trade.signal?.choch_time??trade.ready-300,'#8db6ff']]
 for(const [label,time,color] of markers){
  const index=bars.findIndex(b=>b[0]>=time)
  if(index<0)continue
  ctx.strokeStyle=color;ctx.fillStyle=color;ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(x(index),top);ctx.lineTo(x(index),bottom);ctx.stroke();ctx.setLineDash([])
  ctx.font='bold 10px system-ui';ctx.fillText(label,Math.min(x(index)+4,right-55),top+12)
 }
 const candleWidth=Math.max(2,Math.min(8,(right-left)/bars.length*.55))
 for(let i=0;i<bars.length;i++){
  const b=bars[i],shade=b[4]>=b[1]?'#4fe0bc':'#ff8c89',xx=x(i)
  ctx.strokeStyle=shade;ctx.fillStyle=shade;ctx.lineWidth=1.4
  ctx.beginPath();ctx.moveTo(xx,y(b[2]));ctx.lineTo(xx,y(b[3]));ctx.stroke()
  const a=y(Math.max(b[1],b[4])),z=y(Math.min(b[1],b[4]))
  ctx.fillRect(xx-candleWidth/2,a,candleWidth,Math.max(2,z-a))
 }
 ctx.font='11px system-ui'
 const labels=levels.map(([name,value,color])=>({name,value,color,actual:y(value)})).sort((a,b)=>a.actual-b.actual)
 let previous=top-17
 for(let i=0;i<labels.length;i++){
  const label=labels[i],yy=label.actual
  label.position=Math.min(bottom-(labels.length-i-1)*17,Math.max(yy,previous+17))
  previous=label.position
  const {name,value,color}=label
  ctx.strokeStyle=color;ctx.fillStyle=color;ctx.setLineDash([5,5])
  ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke();ctx.setLineDash([])
  ctx.fillText(name+' '+number(value),right+9,label.position+4)
 }
 ctx.fillStyle='#8fa8c1';ctx.fillText(date(bars[0][0]),left,height-7);ctx.fillText(date(bars.at(-1)[0]),Math.max(left,right-130),height-7)
}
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
