"""Mark the signal body explicitly so legacy wick scores cannot trigger a body alert."""
import json
import re
from market_history import load
from engine import reference_scores

BASIS='body-v1'


def rescore(db,cohort,cache):
    changed=known=0
    previous=None
    candles={}
    scores={}
    rows=db.execute("""SELECT symbol,setup,body FROM paper WHERE k=?
        AND coalesce(json_extract(body,'$.atr_basis'),'')!=? ORDER BY symbol""",
        (cohort,BASIS)).fetchall()
    for symbol,setup,body in rows:
        t=json.loads(body)
        if symbol!=previous:
            previous=symbol
            candles={}
            scores={}
            if re.fullmatch('[A-Za-z0-9]{1,48}_USDT',symbol):
                bars=load(cache/(symbol+'.z')).get('4h',[])
                candles={b.t+14400:b for b in bars}
                scores=reference_scores(bars,body=True)
        old=t.get('atr')
        t.update(atr_basis=BASIS,range_atr=old,atr=None)
        m=re.fullmatch(r'4h-(\d+)-(-?1)',setup)
        stamp=int(m[1]) if m else None
        c=candles.get(stamp)
        if c and t.get('range')==[c.l,c.h]:
            if old is not None and c.h>c.l:
                # Reuse the denominator captured at Ready, including the initial Wilder seed.
                t['atr']=old*(abs(c.c-c.o)/(c.h-c.l))
            else:
                t['atr']=scores.get(stamp)
        known+=int(t['atr'] is not None)
        changed+=1
        db.execute('UPDATE paper SET body=? WHERE k=? AND symbol=? AND setup=?',
                   (json.dumps(t),cohort,symbol,setup))
    db.commit()
    return changed,known


def restore(body):
    row=json.loads(body)
    if row.get('atr_basis')!=BASIS:
        row['atr']=None
        for t in row.get('active',[]):
            t['atr']=None
    return row
