"""Local, read-only futures observer. No account or order APIs."""
import base64,csv,hashlib,json,os,re,sqlite3,time,sys,urllib.request
from pathlib import Path
from costs import enrich
import fresh_start
from engine import reference_scores,atr_limit,TF, PROFILES, scan, Bar
from feeds import FEEDS,validate,demo
from chart import chart,stamp

ENGINES={'crt':scan}
ROOT=Path(__file__).resolve().parent

def config():
    c=json.loads((ROOT/'settings.json').read_text(encoding='utf-8-sig'))
    assert c['strategies'] and c['symbols'] and c['exchanges']
    for s in c['symbols']: assert re.fullmatch('[A-Z0-9]{1,25}_USDT',s)
    for v in c['strategies']:
        atr_limit(v)
        assert 0<v['entry']<1<=v['sl'] and v['tp']<0 and 0<v['hours']<=168
        assert re.fullmatch('[a-zA-Z0-9 ._-]{1,30}',v['name'])
        assert v['engine'] in ENGINES and v['profiles'] and set(v['profiles'])<=PROFILES.keys()
    assert set(c['exchanges'])<=FEEDS.keys()
    return c

def discord(url,r,png):
    if not re.fullmatch(r'https://discord\.com/api/webhooks/\d+/[\w.-]+',url): raise ValueError('Check Discord webhook format')
    boundary='floor'+os.urandom(12).hex()
    message=f"PAPER | {r['exchange']} {r['symbol']} {r['frame']} {r['name']} | {r['status']} | {r['id']}"
    body=(f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'+
          json.dumps({'content':message,'allowed_mentions':{'parse':[]}})+
          f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="paper.png"\r\nContent-Type: image/png\r\n\r\n').encode()+png+f'\r\n--{boundary}--\r\n'.encode()
    request=urllib.request.Request(url,data=body,headers={'Content-Type':'multipart/form-data; boundary='+boundary})
    with urllib.request.urlopen(request,timeout=12) as resp: resp.read()

def candles(db,market,tf,now):
    ex,sym=market
    bars=validate(FEEDS[ex](sym,tf,now),tf,now)
    key=f'{ex}/{sym}/{tf}'
    db.executemany('INSERT OR IGNORE INTO prices VALUES (?,?,?,?,?,?)',[(key,*x) for x in bars if x.t+TF[tf]<=now])
    db.commit()
    history=[Bar(*row) for row in db.execute('SELECT t,o,h,l,c FROM prices WHERE k=? ORDER BY t DESC LIMIT 5000',(key,))][::-1]
    if bars[-1].t+TF[tf]>now: history.append(bars[-1])
    return validate(history,tf,now)

def save_report(folder,db,errors,mode,now,settings):
    rows=[json.loads(x[0]) for x in db.execute('SELECT body FROM journal ORDER BY updated DESC')]
    assumptions=settings.get('paper_costs',dict(fee_bps=0,slippage_bps=0,funding_bps_8h=0))
    enrich(rows,assumptions)
    scores={}
    for row in rows:
        if row['frame']!='4h': continue
        key='/'.join([row['exchange'],row['symbol'],'4h'])
        if key not in scores:
            candles=db.execute('SELECT t,o,h,l,c FROM prices WHERE k=? ORDER BY t',(key,))
            scores[key]=reference_scores((Bar(*x) for x in candles),body=True)
        row['referenceATR']=scores[key].get(row['start'])
    settings=dict(settings,paper_costs=assumptions)
    with (folder/'journal.csv').open('w',newline='',encoding='utf-8') as out:
        keys='id exchange symbol name frame side status updated entry sl tp R execution feeR slippageR fundingR netR referenceATR bias zones events missed'.split()
        writer=csv.DictWriter(out,fieldnames=keys,extrasaction='ignore')
        writer.writeheader()
        for row in rows: writer.writerow({**row,**row.get('levels',{})})
    show=rows[:100]
    for row in show:
        path=folder/(row['key']+'.png')
        if path.exists(): row['png']=base64.b64encode(path.read_bytes()).decode()
    payload=dict(checked=now,rows=show,errors=errors,mode=mode,asof=stamp(now),total=len(rows),settings=settings)
    page=(ROOT/'dashboard.html').read_text(encoding='utf-8-sig').replace('/*DATA*/',json.dumps(payload).replace('<','\\u003c'))
    tmp=folder/'index.tmp'
    tmp.write_text(page,encoding='utf-8')
    tmp.replace(folder/'index.html')

def run(live=False,watch=False):
    folder=ROOT/'data'/('market' if live else 'demo')
    folder.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(folder/'floor.db')
    db.executescript('''
    CREATE TABLE IF NOT EXISTS prices(k,t,o,h,l,c,PRIMARY KEY(k,t));
    CREATE TABLE IF NOT EXISTS journal(id TEXT PRIMARY KEY,updated INTEGER,body TEXT);
    CREATE TABLE IF NOT EXISTS delivered(id TEXT PRIMARY KEY);
    ''')
    started=int(time.time())
    since=fresh_start.cutoff(folder) if live else 0
    url=os.getenv('DISCORD_WEBHOOK','') if live and watch else ''
    while True:
        cfg=config()
        errors=[]
        now=int(time.time())
        if not live:
            fixture,now=demo()
            cfg={**cfg,'exchanges':['DEMO'],'symbols':['TEST_USDT']}
            db.execute('DELETE FROM journal')
        for ex in cfg['exchanges']:
            for sym in cfg['symbols']:
                try:
                    frames=set(f for s in cfg['strategies'] for p in s['profiles'] for f in (p,*PROFILES[p]))
                    data={}
                    if live:
                        for f in sorted(frames,key=TF.get):
                            data[f]=candles(db,(ex,sym),f,now)
                            time.sleep(.25)
                    else: data=fixture
                    for s in cfg['strategies']:
                        version=hashlib.sha256(json.dumps(s,sort_keys=True).encode()).hexdigest()[:8]
                        for p in s['profiles']:
                            if not live and p!='4h': continue
                            for r in ENGINES[s['engine']](data,p,s,now):
                                if not fresh_start.eligible(r,since): continue
                                r.update(exchange=ex,symbol=sym,name=s['name'],settings=s,id=f"{ex}-{sym}-{version}-"+r['id'])
                                k=r['key']=hashlib.sha256(r['id'].encode()).hexdigest()[:24]
                                prior=db.execute('SELECT body FROM journal WHERE id=?',(k,)).fetchone()
                                if prior:
                                    old=json.loads(prior[0])
                                    for event in r['events']:
                                        event[1]=dict(old['events']).get(event[0],event[1])
                                    r['updated']=r['events'][-1][1]
                                    if old['status'] in ['TP','SL','Ambiguous','Expired','Failed CRT','Two-sided']: continue
                                    if old.get('ready') and (old.get('ready')!=r.get('ready') or old['levels']!=r.get('levels')):
                                        errors.append('History changed. Review '+r['id'])
                                        continue
                                path=folder/(k+'.png')
                                if not prior or old['status']!=r['status'] or not path.exists():
                                    path.write_bytes(chart(r,data))
                                db.execute('INSERT OR REPLACE INTO journal VALUES (?,?,?)',(k,r['updated'],json.dumps(r)))
                                db.commit()
                                event=k+r['status']
                                if url and r['updated']>started and now-r['updated']<=300 and not db.execute('SELECT 1 FROM delivered WHERE id=?',(event,)).fetchone():
                                    try:
                                        discord(url,r,path.read_bytes())
                                        db.execute('INSERT INTO delivered VALUES (?)',(event,))
                                        db.commit()
                                    except Exception as err: errors.append('Discord delivery failed: '+type(err).__name__)
                except Exception as err:
                    errors.append(ex+' '+sym+' '+type(err).__name__+' '+str(err)[:140])
        save_report(folder,db,errors,'Market data' if live else 'Synthetic replay',now,cfg)
        print(folder/'index.html',errors,flush=True)
        if not watch or not live:
            db.close()
            return int(bool(errors))
        time.sleep(max(15,cfg['poll_seconds']))

if __name__=='__main__':
    sys.exit(run('--market' in sys.argv,'--watch' in sys.argv))

