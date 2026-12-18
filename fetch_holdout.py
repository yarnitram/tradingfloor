from feeds import mexc,validate
from pathlib import Path
import time,json
out=Path('data/holdout-20261110')
out.mkdir(exist_ok=True,parents=True)
end=1797552000-37*86400
for sym in ['BTC_USDT','ETH_USDT']:
    bars={}
    for i in range(32):
        until=end-1-i*900*300
        cache=out/f'{sym}-{until}.json'
        if not cache.exists():
            for retry in range(3):
                try:
                    batch=validate(mexc(sym,'5m',until),'5m',until)
                    assert len(batch)>=900
                    break
                except Exception:
                    if retry==2: raise
                    time.sleep(2)
            cache.write_text(json.dumps(batch))
            time.sleep(.35)
        for b in json.loads(cache.read_text()): bars[b[0]]=b
    data=[bars[t] for t in range(end-97*86400,end,300)]
    (out/f'{sym}.json').write_text(json.dumps(data))
    print(sym,len(data),data[-1])
