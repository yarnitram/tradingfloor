"""Offline, closed-bar MEXC replay. No live journal or notification calls."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import time

from engine import Bar, TF, reference_scores, scan
from feeds import validate
from market_history import load
from profitability import net_trade, fill_key
from strategy_lab import compare_rows, parameters, match
from universe import write_json

CONFIG=json.loads(Path(__file__).with_name('settings.json').read_text())['strategies'][0]
WINDOWS={'early':('filters-20260805',180),'middle':('holdout-20261110',90),
         'late':('replay-20261217',30)}
PAIRS=('BTC_USDT','ETH_USDT')
DAY=86400


def stamp(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M') if t else ''


def roll(bars,n):
    if not bars or len(bars)%n or bars[0].t%(300*n):
        raise ValueError('Incomplete aggregate')
    return [Bar(group[0].t,group[0].o,max(b.h for b in group),min(b.l for b in group),group[-1].c)
            for i in range(0,len(bars),n) if (group:=bars[i:i+n])]


def replay(symbol,data,start,end):
    if not re.fullmatch('[A-Za-z0-9]{1,48}_USDT',symbol) or not start<end or start%14400 or end%14400:
        raise ValueError('Bad symbol or window')
    closed={}
    for frame in ('5m','15m','4h'):
        step=TF[frame]
        bars=[b for b in data[frame] if b.t+step<=end]
        validate(bars,frame,end)
        if bars[-1].t!=end-step or bars[0].t>start-16*step:
            raise ValueError('Insufficient warm-up')
        closed[frame]=bars
    ratios=reference_scores(closed['4h'],body=True)
    rows=[]
    for t in scan(closed,'4h',CONFIG,end):
        if 'levels' not in t or not start<=t['start']<end or t['ready']>=end:
            continue
        if t['levels']['entry']==t['levels']['sl']:
            continue
        row={k:t[k] for k in ('id','start','ready','symbol','updated','side','levels','status',
                              'bias','zones','confluence_4h','fill','R') if k in t}
        row.update(symbol=symbol,atr=ratios.get(t['start']))
        rows.append(row)
    return rows


def archive(root,window):
    folder,days=WINDOWS[window]
    rows=[]
    bounds=set()
    for symbol in PAIRS:
        raw=json.loads((root/folder/(symbol+'.json')).read_text())
        bars=[Bar(*v) for v in raw]
        if len(bars)!=(days+7)*288:
            raise ValueError('Unexpected archive length')
        end=bars[-1].t+300
        start=end-days*DAY
        bounds.add((start,end))
        data={'5m':bars,'15m':roll(bars,3),'4h':roll(bars,48)}
        rows.extend(replay(symbol,data,start,end))
    if len(bounds)!=1:
        raise ValueError('Different archive dates')
    return dict(start=start,end=end,total=2,used=2,skipped={},config=CONFIG,rows=rows)


def recent(root,now):
    end=now//14400*14400
    start=end-2*DAY
    symbols=json.loads((root/'universe.json').read_text())['symbols']
    rows=[]
    skipped={}
    for symbol in symbols:
        if not re.fullmatch('[A-Za-z0-9]{1,48}_USDT',symbol):
            raise ValueError('Bad symbol')
        try:
            data=load(root/'candles'/(symbol+'.z'))
            rows.extend(replay(symbol,data,start,end))
        except (KeyError,ValueError,OSError) as exc:
            skipped[symbol]=str(exc)[:70]
    if len(skipped)==len(symbols):
        raise ValueError('No usable histories')
    return dict(start=start,end=end,total=len(symbols),used=len(symbols)-len(skipped),
                skipped=skipped,config=CONFIG,rows=rows)


def read_snapshot(folder,name):
    if name not in (*WINDOWS,'recent'):
        raise ValueError('Unknown window')
    snapshot=json.loads((folder/(name+'.json')).read_text())
    if snapshot['config']!=CONFIG:
        raise ValueError('Strategy version mismatch')
    return snapshot


def report(snapshot,query):
    page=compare_rows(snapshot['rows'],query)
    page['window']={k:snapshot[k] for k in ('start','end','used','total')}
    page['window']['states']=dict(Counter(t['status'] for t in snapshot['rows']))
    return page


def split_report(folder,name,query):
    snapshot=read_snapshot(folder,name)
    page=report(snapshot,query)
    page['periods']=[]
    if name in WINDOWS:
        for key in WINDOWS:
            other=page if key==name else report(read_snapshot(folder,key),query)
            page['periods'].append(dict(window=other['window'],rule=other['rules'][0]))
    return page


def export(snapshot,query):
    rules=parameters(query)
    stream=io.StringIO(newline='')
    writer=csv.writer(stream)
    writer.writerow(['window_start_utc','window_end_utc','symbol','setup','side','ready_utc',
                     'status','fill_utc','updated_utc','entry','sl','tp','body_atr_ratio','bias_4h',
                     'bias_15m','fvg','ifvg','custom_match','counted_custom_close','gross_R','net_R'])
    seen=set()
    for t in snapshot['rows']:
        keep=match(t,*rules)
        cost=net_trade(t)
        counted=bool(keep and cost and fill_key(t) not in seen)
        if counted:
            seen.add(fill_key(t))
        writer.writerow([stamp(snapshot['start']),stamp(snapshot['end']),t['symbol'],t['id'],
            'Long' if t['side']==1 else 'Short',stamp(t['ready']),t['status'],stamp(t.get('fill')),
            stamp(t['updated']),*[t['levels'][k] for k in ('entry','sl','tp')],t['atr'],
            t['bias']['4h'],t['bias']['15m'],'FVG' in t['zones'],'iFVG' in t['zones'],
            keep,counted,t.get('R'),cost['netR'] if cost else None])
    return stream.getvalue()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['archive','recent'])
    args=parser.parse_args()
    root=Path('data')
    folder=root/'market-v2/research-body'
    folder.mkdir(parents=True,exist_ok=True)
    for key in WINDOWS if args.mode=='archive' else ['recent']:
        snapshot=recent(root/'market-v2',int(time.time())) if key=='recent' else archive(root,key)
        write_json(folder/(key+'.json'),snapshot)
        print(key,stamp(snapshot['start']),stamp(snapshot['end']),snapshot['used'],snapshot['total'],
              report(snapshot,{})['all'],flush=True)
