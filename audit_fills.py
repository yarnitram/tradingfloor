import sqlite3,json
from pathlib import Path
from costs import enrich
db=sqlite3.connect('file:data/market/floor.db?mode=ro',uri=True)
rows=[json.loads(x[0]) for x in db.execute('select body from journal') if json.loads(x[0])['status'] in ('TP','SL')]
enrich(rows,json.loads(Path('settings.json').read_text())['paper_costs'])
unique={}
for r in rows:
    d=r['side']
    l=r['levels']
    e=r['signal']
    assert all(abs(l[k]-(e['wick']+(e['origin']-e['wick'])*v))<1e-7 for k,v in [('entry',.382),('sl',1.05),('tp',-2)])
    assert r['ready']==max(r['close'],e['time'])
    market=r['exchange']+'/'+r['symbol']+'/'
    lo,hi,close=db.execute('select l,h,c from prices where k=? and t=?',(market+'4h',r['start'])).fetchone()
    a,b=r['range']
    assert a<close<b and (lo<a if d==1 else hi>b)
    bars=db.execute('select t,l,h from prices where k=? and t>=? and t<? order by t',(market+'5m',e['time'],r['updated'])).fetchall()
    assert [x[0] for x in bars]==list(range(e['time'],r['updated'],300))
    fill=None
    for t,low,high in bars:
        if fill is None:
            if not (low<=l['entry'] if d==1 else high>=l['entry']): continue
            assert r['ready']<=t<r['expires']
            fill=t+300
        stop=low<=l['sl'] if d==1 else high>=l['sl']
        target=high>=l['tp'] if d==1 else low<=l['tp']
        if stop or target:
            assert not (target and (stop or fill==t+300))
            assert (fill,t+300,'SL' if stop else 'TP')==(dict(r['events'])['Open'],r['updated'],r['status'])
            break
    else: raise AssertionError('No exit')
    unique[r['execution']]=r
    print(r['symbol'],r['status'],r['key'],round(r['netR'],4))
assert rows
print(len(rows),len(unique),sum(x['R'] for x in unique.values()),sum(x['netR'] for x in unique.values()))

