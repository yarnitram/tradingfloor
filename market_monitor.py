"""Market-wide shadow scanner. All timestamps are UTC seconds, no order APIs."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import gzip
import re
import logging
import os
import sqlite3
import threading
import time

import paper_journal as journal
import lifecycle
import strategy_lab
import historical_lab
import discord_routes as routing
import body_atr
import daily_crt
import sweep_choch
import ltf_dark
import profitability
import fresh_start
import urllib.parse
from contextlib import closing
from scan_health import history
from market_alerts import Alerts, initialize as init_delivery
from engine import Bar, reference_scores, scan, TF
from market_history import update, load
from universe import refresh
from ticker_stream import Tickers

ROOT = Path(__file__).resolve().parent
STATE = Path('data/market-v2')
CACHE = STATE/'candles'
CONFIG = json.loads((ROOT/'settings.json').read_text())['strategies'][0]
TICKERS = Tickers()
LOCK = threading.Lock()
BOOK = {}
HEALTH = {}
READY = ('Ready','Open','Confirmed')


def sweep_frame_report(db,key,frame_names=sweep_choch.FRAMES):
    frames={name:dict(frame=name,Ready=0,Open=0,TP=0,SL=0,Expired=0,
                      Ambiguous=0,Gap=0,gross=0.0,net=0.0) for name in frame_names}
    for body, in db.execute('SELECT body FROM paper WHERE k=?',(key,)):
        trade=json.loads(body)
        row=frames.get(trade.get('frame'))
        if row is None:
            continue
        status=trade['status']
        if status in row:
            row[status]+=1
        if status in ('TP','SL'):
            row['gross']+=trade['R']
            row['net']+=profitability.net_trade(trade)['netR']
    for row in frames.values():
        row['gross']=round(row['gross'],3)
        row['net']=round(row['net'],3)
    return list(frames.values())


def aggregate(bars, stamp):
    return Bar(stamp,bars[0].o,max(x.h for x in bars),min(x.l for x in bars),bars[-1].c)


def analyze(data, now, collect=False, since=0):
    # The in-progress higher bars may predate the 5m poll. Rebuild them from 5m.
    current = now//14400*14400
    five = data['5m']
    if five[-1].t<now//300*300-300 or five[-1].t>now:
        raise ValueError('stale 5m')
    big = {}
    for frame in ('4h','15m'):
        step = TF[frame]
        start = now//step*step
        closed = [b for b in data[frame] if b.t<start]
        if not closed or closed[-1].t!=start-step:
            raise ValueError('history rollover')
        tail = [b for b in five if b.t>=start]
        if tail and tail[0].t!=start:
            raise ValueError('partial candle')
        big[frame] = closed + ([aggregate(tail,start)] if tail else [])
    ref = next(b for b in reversed(big['4h']) if b.t==current-14400)
    ratios = reference_scores(big['4h'],body=True)
    ratio = ratios.get(current)
    if ratio is None:
        raise ValueError('ATR warm-up')
    signals = [s for s in scan(dict(big,**{'5m':five}),'4h',
                               dict(CONFIG,external_structure=True),now)
               if fresh_start.eligible(s,since)]
    tail = [b for b in five if b.t>=current]
    active = []
    for row in signals:
        if row['status'] not in READY:
            continue
        active.append({k:row[k] for k in ('id','start','side','status','levels','ready','expires','signal','range','bias','zones','confluence_4h','fill') if k in row})
        active[-1]['atr'] = ratios.get(row['start'])
    active.sort(key=lambda x:(READY.index(x['status']),-x['start']))
    if collect:
        result_events = routing.milestones(signals,ratios,now)
        result_events.extend(routing.watch_events(ref,current,ratio,signals,five,now,since))
        candidates = [dict({k:s[k] for k in ('id','side','levels','ready','expires','range','signal','bias','zones','confluence_4h') if k in s},
                           atr=ratios.get(s['start']),atr_basis=body_atr.BASIS)
                      for s in signals if 'levels' in s and s['status']!='Failed CRT'
                      and s['levels']['entry'] != s['levels']['sl']]
    result = dict(asof=now,atr_basis=body_atr.BASIS,period=current,lo=ref.l,hi=ref.h,atr=ratio,
                low=min((x.l for x in tail),default=None),high=max((x.h for x in tail),default=None),
                active=active)
    if collect:
        result['_milestones']=result_events
        result['_sweep_bars']=sweep_choch.sources(five,now,data)
        result['_sweep_candidates']=[candidate for frame in sweep_choch.FRAMES
            for candidate in sweep_choch.scan_frame(five,frame,now,result['_sweep_bars'][frame])]
        result['_ltf_bars']=ltf_dark.sources(data,now)
        result['_ltf_candidates']=ltf_dark.scan(data,now,result['_ltf_bars'])
        return result,candidates,five
    return result


def snapshot(now):
    ticks,stream=TICKERS.snapshot()
    with LOCK:
        book=BOOK.copy()
        health=HEALTH.copy()
    rows=[]
    for sym,item in book.items():
        row=dict(item,symbol=sym)
        tick=ticks.get(sym)
        if tick:
            row.update(tick=tick[0],price=tick[1])
        if row.get('period')==now//14400*14400 and not row.get('error'):
            low,high=row['low'],row['high']
            if tick and tick[0]>=row['period']:
                low=min(low,tick[2]) if low is not None else tick[2]
                high=max(high,tick[3]) if high is not None else tick[3]
            down=low is not None and low<row['lo']
            up=high is not None and high>row['hi']
            row['sweep']='Two-sided' if down and up else 'Low' if down else 'High' if up else 'Inside'
        daily=dict(row['daily']) if row.get('daily') else None
        if daily is not None:
            row['daily']=daily
        if daily and daily.get('period')==now//86400*86400 and daily.get('lo') is not None:
            low,high=daily.get('low'),daily.get('high')
            if tick and tick[0]>=daily['period']:
                low=min(low,tick[2]) if low is not None else tick[2]
                high=max(high,tick[3]) if high is not None else tick[3]
            down=low is not None and low<daily['lo']
            up=high is not None and high>daily['hi']
            daily['sweep']='Two-sided' if down and up else 'Low' if down else 'High' if up else 'Inside'
        rows.append(row)
    return dict(now=now,stream=stream,health=health,rows=rows)


def chart_data(path):
    match = re.fullmatch(r'/bars/([A-Za-z0-9]{1,48}_USDT)/(1d|4h|1h|30m|15m|5m|3m)', path)
    if not match:
        return None
    symbol, frame = match.groups()
    with LOCK:
        if symbol not in BOOK:
            return None
    data=load(CACHE / (symbol + '.z'))
    candles=(ltf_dark.sources(data,int(time.time()))['30m'] if frame=='30m'
             else data.get(frame))
    if not candles:
        return None
    return dict(symbol=symbol,frame=frame,seconds=TF[frame],bars=candles[-900:])


class View(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ('/','/daily'):
            html=(ROOT/'market.html').read_text(encoding='utf8')
            folder=STATE/'research-body'
            for name in (*historical_lab.WINDOWS,'recent'):
                available=(folder/(name+'.json')).is_file() if name=='recent' else all(
                    (folder/(part+'.json')).is_file() for part in historical_lab.WINDOWS)
                if not available:
                    html=re.sub(f'<option value="{name}">[^<]+</option>','',html)
            if not folder.exists():
                html=html.replace('Forward + historical','Forward journal')
            if self.path=='/daily':
                html=html.replace('Market Watch · Trading Floor','1D CRT · Trading Floor')
                html=html.replace('<h1>Market watch</h1>','<h1>1D CRT market watch</h1>')
                html=html.replace('<a class="right up" href="/daily">Open 1D CRT ↗</a>',
                                  '<a class="right up" href="/">Open 4H CRT ↗</a>')
                html=html.replace('<div id="totals"></div>',
                                  '<p class="muted">1H FVG/iFVG is context · 15M CHoCH/MSS after the sweep can create a log-fib 0.382 setup when C3 closes · TP1 −2 · TP2 opposite C1 boundary</p><div id="totals"></div>')
                html=html.replace('id="labPanel">','id="labPanel" hidden>')
                html=html.replace('4H body / ATR','1D body / ATR').replace('prior 4H Wilder ATR','prior 1D Wilder ATR')
                html=html.replace('<button data-tf="4h" aria-pressed="true">4H</button><button data-tf="15m">15m</button><button data-tf="5m">5m</button>',
                                  '<button data-tf="1d" aria-pressed="true">1D</button><button data-tf="1h">1H</button><button data-tf="15m">15m</button>')
                html=html.replace('current 4H range','current 1D range')
                html=html.replace('<script src="/watch.js"></script>',
                                  '<script>window.CRT_MODE="1d"</script><script src="/watch.js"></script>')
            body=html.encode()
            mime='text/html'
        elif self.path=='/market.json':
            body=json.dumps(snapshot(int(time.time())),allow_nan=False,separators=(',',':')).encode()
            mime='application/json'
        elif self.path=='/sweep':
            body=(ROOT/'sweep.html').read_bytes()
            mime='text/html'
        elif self.path=='/ltf':
            body=(ROOT/'ltf.html').read_bytes()
            mime='text/html'
        elif self.path=='/sweep.js':
            body=(ROOT/'sweep.js').read_bytes()
            mime='text/javascript'
        elif self.path=='/sweep.json':
            with LOCK:
                page=dict(now=int(time.time()),journal=HEALTH.get('sweep_journal'),
                          frames=HEALTH.get('sweep_frames',[]),
                          completed=HEALTH.get('completed'),failures=HEALTH.get('failures'),
                          scanned=HEALTH.get('done'),scan_pairs=HEALTH.get('sweep_scanned'),
                          matches=HEALTH.get('sweep_matches',{}),discord=bool(os.getenv(routing.DARK)))
            body=json.dumps(page,allow_nan=False,separators=(',',':')).encode()
            mime='application/json'
        elif self.path=='/ltf.json':
            with LOCK:
                page=dict(now=int(time.time()),journal=HEALTH.get('ltf_journal'),
                          frames=HEALTH.get('ltf_frames',[]),
                          completed=HEALTH.get('completed'),failures=HEALTH.get('failures'),
                          scanned=HEALTH.get('done'),scan_pairs=HEALTH.get('ltf_scanned'),
                          matches=HEALTH.get('ltf_matches',{}),
                          available=HEALTH.get('ltf_available',{}),
                          discord=HEALTH.get('ltf_discord',False))
            body=json.dumps(page,allow_nan=False,separators=(',',':')).encode()
            mime='application/json'
        elif self.path.split('?')[0] in ('/sweep/trades.json','/ltf/trades.json'):
            try:
                is_ltf=self.path.startswith('/ltf/')
                query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query,
                                            max_num_fields=3)
                frame=query.get('frame',[''])[0]
                status=query.get('status',[''])[0]
                search=query.get('q',[''])[0].strip().upper()[:48]
                if frame not in (('',)+ltf_dark.FRAMES if is_ltf else ('',)+sweep_choch.FRAMES) or status not in (
                    '','Ready','Open','TP','SL','Expired','Ambiguous','Gap'):
                    raise ValueError('Invalid filter')
                with closing(sqlite3.connect((STATE/'signals.db').resolve().as_uri()+'?mode=ro',uri=True)) as reader:
                    where="k=? AND (?='' OR json_extract(body,'$.frame')=?) AND (?='' OR status=?) AND instr(symbol,?)>0"
                    params=(self.server.ltf_cohort if is_ltf else self.server.sweep_cohort,
                            frame,frame,status,status,search)
                    count=reader.execute('SELECT count(*) FROM paper WHERE '+where,params).fetchone()[0]
                    rows=[json.loads(row[0]) for row in reader.execute(
                        'SELECT body FROM paper WHERE '+where+
                        " ORDER BY json_extract(body,'$.updated') DESC LIMIT 100",params)]
                body=json.dumps(dict(count=count,rows=rows,limit=100),allow_nan=False,
                                separators=(',',':')).encode()
                mime='application/json'
            except ValueError:
                return self.send_error(400)
        elif self.path.split('?')[0] in ('/replay.json','/replay.csv'):
            try:
                query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query,
                                            keep_blank_values=True,max_num_fields=4)
                name,=query.pop('window',[])
                folder=STATE/'research-body'
                if self.path.startswith('/replay.csv?'):
                    sample=historical_lab.read_snapshot(folder,name)
                    body=historical_lab.export(sample,query).encode()
                    mime='text/csv'
                else:
                    page=historical_lab.split_report(folder,name,query)
                    body=json.dumps(page,allow_nan=False).encode()
                    mime='application/json'
            except FileNotFoundError:
                return self.send_error(404)
            except ValueError:
                return self.send_error(400)
        elif self.path.split('?')[0]=='/lab.json':
            try:
                query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query,
                                            keep_blank_values=True,max_num_fields=3)
                with closing(sqlite3.connect((STATE/'signals.db').resolve().as_uri()+'?mode=ro',uri=True)) as reader:
                    page=strategy_lab.compare(reader,self.server.cohort,query)
            except ValueError:
                return self.send_error(400)
            body=json.dumps(page,allow_nan=False).encode()
            mime='application/json'
        elif self.path.split('?')[0] in ('/timeline.json','/daily/timeline.json'):
            try:
                query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query,max_num_fields=3)
                with closing(sqlite3.connect((STATE/'signals.db').resolve().as_uri()+'?mode=ro',uri=True)) as reader:
                    key=self.server.daily_cohort if self.path.startswith('/daily/') else self.server.cohort
                    page=lifecycle.timeline(reader,key,self.server.scope,
                        query.get('symbol',[''])[0],query.get('phase',[''])[0],int(query.get('offset',['0'])[0]))
            except ValueError:
                return self.send_error(400)
            body=json.dumps(page,allow_nan=False).encode()
            mime='application/json'
        elif self.path=='/watch.js':
            body=(ROOT/'watch.js').read_bytes()
            mime='text/javascript'
        else:
            data=chart_data(self.path)
            if data is None:
                return self.send_error(404)
            body=json.dumps(data,allow_nan=False,separators=(',',':')).encode()
            mime='application/json'
        compress='gzip' in self.headers.get('Accept-Encoding','')
        if compress:
            body=gzip.compress(body,compresslevel=1)
        self.send_response(200)
        if compress:
            self.send_header('Content-Encoding','gzip')
        if mime=='text/csv':
            self.send_header('Content-Disposition',f'attachment; filename="CRT-{name}.csv"')
        self.send_header('Vary','Accept-Encoding')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self,*args):
        pass


def examine(sym,since=0,daily_since=None):
    try:
        data=update(CACHE,sym)
        now=int(time.time())
        row,candidates,bars=analyze(data,now,True,since)
        try:
            daily,daily_candidates,daily_events=daily_crt.analyze(
                data,now,since if daily_since is None else daily_since)
        except (KeyError,ValueError,IndexError) as exc:
            daily,daily_candidates,daily_events=(
                dict(error=type(exc).__name__+': '+str(exc)[:80],active=[]),[],[])
        row['daily']=daily
        row['_daily_candidates']=daily_candidates
        row['_daily_milestones']=daily_events
        return row,candidates,bars
    except Exception as exc:
        return dict(error=type(exc).__name__+': '+str(exc)[:80],asof=int(time.time())), [], []


def delivery_status(status,queued,dropped):
    with LOCK:
        if status=='Sent':
            HEALTH['discord_sent']=HEALTH.get('discord_sent',0)+1
        HEALTH.update(discord=status, discord_at=int(time.time()),
                      discord_queue=queued, discord_dropped=dropped)


def scan_order(pairs, book, now):
    def priority(symbol):
        row=book[symbol]
        age=row.get('asof',0)
        urgent=(any(t['status'] in ('Ready','Open') for t in row.get('active',[])) or
                any(t['status'] in ('Ready','Open') for t in row.get('daily',{}).get('active',[])))
        return (0 if now-age>600 else 1 if urgent else 2,age,symbol)
    return sorted(pairs,key=priority)


def serve():
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("tfmarket.charts").setLevel(logging.INFO)
    CACHE.mkdir(parents=True,exist_ok=True)
    listing=STATE/'universe.json'
    pivot3_since=fresh_start.activation(STATE,'pivot3')
    since=max(fresh_start.cutoff(STATE,'4h'),pivot3_since)
    daily_since=max(fresh_start.cutoff(STATE,'1d'),pivot3_since)
    db=sqlite3.connect(STATE/'signals.db',timeout=25)
    db.execute('CREATE TABLE IF NOT EXISTS latest(symbol TEXT PRIMARY KEY, body TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS transitions(symbol TEXT, setup TEXT, status TEXT, seen INTEGER, body TEXT, PRIMARY KEY(symbol,setup,status))')
    cohort=journal.initialize(db,CONFIG,int(time.time()))
    daily_cohort=journal.initialize(db,daily_crt.CONFIG,int(time.time()),frame='1d')
    legacy_sweep_cohort=journal.initialize(db,{'engine':'bos_choch','version':2,
                                         'frames':sweep_choch.FRAMES,'reward':2.85},int(time.time()))
    sweep_cohort=journal.initialize(db,{'engine':'bos_choch','version':3,
                                         'frames':sweep_choch.FRAMES,'reward':2.85,
                                         'structure':'external-range-v1'},int(time.time()))
    legacy_ltf_cohort=journal.initialize(db,{'engine':'ltf_bos_choch','version':1,
                                       'frames':ltf_dark.JOURNAL_FRAMES,'break':'body-close',
                                       'reward':2.85},int(time.time()))
    ltf_cohort=journal.initialize(db,{'engine':'ltf_bos_choch','version':2,
                                      'frames':ltf_dark.JOURNAL_FRAMES,'break':'body-close',
                                      'reward':2.85,'structure':'external-range-v1'},
                                  int(time.time()))
    ltf_three_since=journal.initialize(db,{'engine':'ltf_3m_activation','version':1},
                                       int(time.time()),frame='3m')[1]
    body_atr.rescore(db,cohort[0],CACHE)
    routes=routing.routes(cohort[0])
    dark_routes={key:value for key,value in routing.routes(sweep_cohort[0]).items()
                 if key in (routing.DARK,routing.DARK_JOURNAL)}
    ltf_routes={key:value for key,value in routing.routes(ltf_cohort[0]).items()
                if key==routing.LTF_DARK}
    legacy_dark_routes={key:value for key,value in routing.routes(legacy_sweep_cohort[0]).items()
                        if key in (routing.DARK,routing.DARK_JOURNAL)}
    legacy_ltf_routes={key:value for key,value in routing.routes(legacy_ltf_cohort[0]).items()
                       if key==routing.LTF_DARK}
    routes={key:value for key,value in routes.items()
            if key not in (routing.DARK,routing.DARK_JOURNAL,routing.LTF_DARK)}
    delivery='Waiting' if routes else 'Off'
    scope=routes.get(routing.DEFAULT,cohort[0]+'/disabled')
    for bucket in (set(routes.values())|set(dark_routes.values())|
                   set(ltf_routes.values())|set(legacy_dark_routes.values())|
                   set(legacy_ltf_routes.values())|{scope}):
        init_delivery(db,bucket)
    with LOCK:
        HEALTH.update(since=since,daily_since=daily_since,timing=history(db),journal=journal.report(db,cohort,int(time.time())),
                      daily_journal=journal.report(db,daily_cohort,int(time.time())),
                      sweep_journal=journal.report(db,sweep_cohort,int(time.time())),
                      sweep_frames=sweep_frame_report(db,sweep_cohort[0]),
                      ltf_journal=journal.report(db,ltf_cohort,int(time.time())),
                      ltf_frames=sweep_frame_report(db,ltf_cohort[0],ltf_dark.FRAMES),
                      ltf_discord=bool(ltf_routes),discord=delivery)
        BOOK.update((s,body_atr.restore(body)) for s,body in db.execute('SELECT * FROM latest'))
    alerts=Alerts(delivery_status,path=STATE/'signals.db',scope=scope,routes=routes) if delivery!='Off' else None
    if alerts:
        threading.Thread(target=alerts.run,daemon=True).start()
    dark_alerts=Alerts(delivery_status,path=STATE/'signals.db',routes=dark_routes) if dark_routes else None
    if dark_alerts:
        threading.Thread(target=dark_alerts.run,daemon=True).start()
    ltf_alerts=Alerts(delivery_status,path=STATE/'signals.db',routes=ltf_routes) if ltf_routes else None
    if ltf_alerts:
        threading.Thread(target=ltf_alerts.run,daemon=True).start()
    legacy_dark_alerts=(Alerts(delivery_status,path=STATE/'signals.db',routes=legacy_dark_routes)
                        if legacy_dark_routes else None)
    if legacy_dark_alerts:
        threading.Thread(target=legacy_dark_alerts.run,daemon=True).start()
    legacy_ltf_alerts=(Alerts(delivery_status,path=STATE/'signals.db',routes=legacy_ltf_routes)
                       if legacy_ltf_routes else None)
    if legacy_ltf_alerts:
        threading.Thread(target=legacy_ltf_alerts.run,daemon=True).start()
    server=ThreadingHTTPServer(('127.0.0.1',8789),View)
    server.cohort,server.scope,server.sweep_cohort,server.daily_cohort,server.ltf_cohort=(
        cohort[0],routes or scope,sweep_cohort[0],daily_cohort[0],ltf_cohort[0])
    threading.Thread(target=server.serve_forever,daemon=True).start()
    threading.Thread(target=TICKERS.run,daemon=True).start()
    inventory=json.loads(listing.read_text()) if listing.exists() else {}
    next_refresh=0
    while True:
        started=int(time.time())
        if started>=next_refresh:
            try:
                inventory=refresh(listing)
                next_refresh=started+3600
                with LOCK:
                    HEALTH.update(discovery_error=None)
            except Exception as exc:
                next_refresh=started+300
                with LOCK:
                    HEALTH.update(discovery_error=type(exc).__name__)
                logging.exception('Discovery unavailable')
        if not inventory:
            time.sleep(30)
            continue
        pairs=set(inventory['symbols'])
        with LOCK:
            for sym in set(BOOK)-pairs:
                del BOOK[sym]
            for sym in pairs:
                BOOK.setdefault(sym,{})
            HEALTH.update(inventory=inventory['asof'],started=started,done=0,
                          added=len(inventory['added']),removed=len(inventory['removed']))
        order=scan_order(pairs,BOOK,started)
        cpu_start=time.process_time()
        failures=0
        daily_unavailable=0
        events=[]
        sweep_matches={frame:0 for frame in sweep_choch.FRAMES}
        ltf_matches={frame:0 for frame in ltf_dark.FRAMES}
        ltf_available={frame:0 for frame in ltf_dark.FRAMES}
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures={pool.submit(examine,s,since,daily_since):s for s in order}
            for i,f in enumerate(as_completed(futures),1):
                sym=futures.pop(f)
                row,candidates,bars=f.result()
                pending=row.pop('_milestones',[])
                daily_candidates=row.pop('_daily_candidates',[])
                daily_pending=row.pop('_daily_milestones',[])
                sweep_candidates=row.pop('_sweep_candidates',[])
                sweep_bars=row.pop('_sweep_bars',{})
                ltf_candidates=row.pop('_ltf_candidates',[])
                ltf_bars=row.pop('_ltf_bars',{})
                sweep_candidates=[s for s in sweep_candidates if s['ready']>=pivot3_since]
                ltf_candidates=ltf_dark.forward(ltf_candidates,max(ltf_three_since,pivot3_since))
                ltf_candidates=[s for s in ltf_candidates if s['ready']>=pivot3_since]
                for candidate in sweep_candidates:
                    sweep_matches[candidate['frame']]+=1
                for candidate in ltf_candidates:
                    ltf_matches[candidate['frame']]+=1
                for frame in ltf_dark.FRAMES:
                    ltf_available[frame]+=bool(ltf_bars.get(frame))
                if bars:
                    changes=journal.record(db,cohort,sym,candidates,bars,row['asof'])
                    daily_changes=journal.record(db,daily_cohort,sym,daily_candidates,bars,row['asof'])
                    dark_changes=journal.record(db,sweep_cohort,sym,sweep_candidates,sweep_bars,row['asof'])
                    ltf_changes=journal.record(db,ltf_cohort,sym,ltf_candidates,ltf_bars,row['asof'])
                    legacy_dark_changes=journal.record(
                        db,legacy_sweep_cohort,sym,[],sweep_bars,row['asof'])
                    legacy_ltf_changes=journal.record(
                        db,legacy_ltf_cohort,sym,[],ltf_bars,row['asof'])
                    if dark_alerts and dark_changes:
                        dark_alerts.dropped+=dark_alerts.enqueue(
                            db,(dict(t,strategy='dark_system') for t in dark_changes))
                    if ltf_alerts and ltf_changes:
                        ltf_alerts.dropped+=ltf_alerts.enqueue(
                            db,(dict(t,strategy='ltf_dark_system') for t in ltf_changes))
                    if legacy_dark_alerts and legacy_dark_changes:
                        legacy_dark_alerts.dropped+=legacy_dark_alerts.enqueue(
                            db,(dict(t,strategy='dark_system') for t in legacy_dark_changes))
                    if legacy_ltf_alerts and legacy_ltf_changes:
                        legacy_ltf_alerts.dropped+=legacy_ltf_alerts.enqueue(
                            db,(dict(t,strategy='ltf_dark_system') for t in legacy_ltf_changes))
                    pending=[t for t in pending if (t['status'] if t['status'] in
                             ('Confirmed',*routing.WATCH_STAGES) else routing.RESULTS) in routes]
                    events.extend(routing.events(db,cohort[0],sym,pending,changes))
                    daily_pending=[t for t in daily_pending if (t['status'] if t['status']=='Confirmed'
                                  else routing.RESULTS) in routes]
                    events.extend(routing.events(db,daily_cohort[0],sym,daily_pending,daily_changes))
                failures+=int('error' in row)
                daily_unavailable+=int('error' in row.get('daily',{}))
                with LOCK:
                    BOOK[sym]=row
                    HEALTH['done']=i
                db.execute('INSERT OR REPLACE INTO latest VALUES (?,?)',(sym,json.dumps(row)))
                for sig in row.get('active',[]):
                    db.execute('INSERT OR IGNORE INTO transitions VALUES (?,?,?,?,?)',
                               (sym,sig['id'],sig['status'],row['asof'],json.dumps(sig)))
                if (events or (dark_alerts and bars and dark_changes) or
                        (ltf_alerts and bars and ltf_changes) or
                        (legacy_dark_alerts and bars and legacy_dark_changes) or
                        (legacy_ltf_alerts and bars and legacy_ltf_changes) or i%5==0):
                    if alerts and events:
                        alerts.dropped+=alerts.enqueue(db,events)
                    db.commit()
                    if alerts and events:
                        queued=alerts.depth(db)
                        with LOCK:
                            HEALTH['discord_queue']=queued
                        alerts.wake.set()
                    if dark_alerts and bars and dark_changes:
                        dark_alerts.wake.set()
                    if ltf_alerts and bars and ltf_changes:
                        ltf_alerts.wake.set()
                    if legacy_dark_alerts and bars and legacy_dark_changes:
                        legacy_dark_alerts.wake.set()
                    if legacy_ltf_alerts and bars and legacy_ltf_changes:
                        legacy_ltf_alerts.wake.set()
                    events.clear()
        db.commit()
        stats=journal.report(db,cohort,int(time.time()))
        daily_stats=journal.report(db,daily_cohort,int(time.time()))
        sweep_stats=journal.report(db,sweep_cohort,int(time.time()))
        sweep_frames=sweep_frame_report(db,sweep_cohort[0])
        ltf_stats=journal.report(db,ltf_cohort,int(time.time()))
        ltf_frames=sweep_frame_report(db,ltf_cohort[0],ltf_dark.FRAMES)
        finished=int(time.time())
        cpu=round(time.process_time()-cpu_start,2)
        timing=history(db,(finished,finished-started,cpu,len(pairs),failures))
        with LOCK:
            HEALTH.update(journal=stats,daily_journal=daily_stats,
                          sweep_journal=sweep_stats,sweep_frames=sweep_frames,
                          sweep_matches=sweep_matches,sweep_scanned=len(pairs)-failures,
                          ltf_journal=ltf_stats,ltf_frames=ltf_frames,
                          ltf_matches=ltf_matches,ltf_scanned=len(pairs)-failures,
                          ltf_available=ltf_available,
                          timing=timing,cpu_seconds=cpu,
                          completed=finished,seconds=finished-started,failures=failures,
                          daily_unavailable=daily_unavailable)
        print('Cycle',len(pairs),'pairs',failures,'unavailable',finished-started,'seconds',TICKERS.snapshot()[1],flush=True)
        time.sleep(max(2,(started//300+1)*300+5-finished))


if __name__=='__main__':
    serve()
