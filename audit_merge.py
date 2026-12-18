from audit_regression import Audit,candidate,out
from pathlib import Path
from copy import deepcopy
from costs import enrich
a=Audit()
a.setUp()
closed=a.target(candidate)
a.now=closed['fill']-150
for k,s in [('5m',0),('15m',900),('4h',14400)]:
    a.data[k]=[b for b in a.data[k] if b.t+s<=a.now and b.t<a.now]
live=a.target(candidate)
source=Path('app.py').read_text()
marker="r['updated']=r['events'][-1][1]"
assert source.count(marker)==1
source=source.replace(marker,marker+"\n                                    if 'fill' in r: r['fill']=dict(r['events'])['Open']")
compile(source,'app.py','exec')
(out/'candidate_app.py').write_text(source)
for previous in [live,deepcopy(live)]:
    r=deepcopy(closed)
    for event in r['events']:
        event[1]=dict(previous['events']).get(event[0],event[1])
    r['updated']=r['events'][-1][1]
    if 'fill' in r: r['fill']=dict(r['events'])['Open']
    for item in (previous,r):
        item.update(exchange='DEMO',symbol='TEST_USDT',id='DEMO-TEST_USDT-v1-4h-1')
    enrich([previous,r],dict(fee_bps=2,slippage_bps=1,funding_bps_8h=1))
    assert previous['execution']==r['execution'] and r['fill']==a.now==dict(r['events'])['Open']
    assert r['status']==closed['status'] and r['updated']==closed['updated']
print('Simulated merge: observation, fill and execution consistent')
