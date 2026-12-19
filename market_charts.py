"""Prepare Discord attachments in the alert thread using only cached candles."""
from pathlib import Path
import logging
import os
import re

from market_history import load
from engine import Bar


def context(event,bars):
    last=bars[-1].c
    levels=event['levels']
    risk=abs(levels['sl']-levels['entry'])
    text=f"5m close {last:.9g}"
    if risk:
        text+=f" · {abs(last-levels['entry'])/risk:.2f}R from entry"
    if len(bars)>=200:
        ema=sum(b.c for b in bars[:200])/200
        for b in bars[200:]:
            ema+=(b.c-ema)*2/201
        relation='above' if last>ema else 'below' if last<ema else 'at'
        text+=f" · {relation} 5m EMA200 ({ema:.9g})"
    return text


def render(event, root=Path('data/market-v2/candles')):
    from signal_card import chart
    symbol = event['symbol']
    if not re.fullmatch(r'[A-Za-z0-9]{1,48}_USDT', symbol):
        raise ValueError('Unsupported symbol')
    match = re.fullmatch(r'4h-(\d+)-(-?1)', event['id'])
    if not match:
        raise ValueError('Unsupported setup')
    close = int(match[1]) + 14400
    data = load(root / (symbol+'.z'))
    if event.get('status') == 'Swept':
        start=close-14400
        closed=[b for b in data['4h'] if b.t+14400<=start]
        part=[b for b in data['5m'] if start<=b.t<event['updated']]
        if (not closed or closed[-1].t+14400!=start or not part or
                part[0].t!=start or part[-1].t+300!=event['updated'] or
                any(b.t+300!=part[i+1].t for i,b in enumerate(part[:-1]))):
            raise ValueError('Missing closed sweep candles')
        c2=Bar(start,part[0].o,max(b.h for b in part),min(b.l for b in part),part[-1].c)
        event['_sweep']=c2.l if event['side']==1 else c2.h
        event['_partial_4h']=start
        row=dict(event,exchange='MEXC',name='CRT 4H',frame='4h',close=close,market_chart=True)
        return chart(row,{'4h':closed+[c2]})
    # Exclude forming candles even if the setup is Open.
    frames=[('4h',14400)]
    if 'levels' in event:
        frames.extend([('15m',900),('5m',300)])
    for frame, step in frames:
        cutoff = (max(close,event['updated']//14400*14400)
                  if frame == '4h' and 'levels' in event else
                  close if frame == '4h' else event['updated'])
        data[frame] = [b for b in data[frame] if b.t+step <= cutoff]
        if not data[frame] or data[frame][-1].t+step != cutoff//step*step:
            raise ValueError('Missing closed candles')
    if len(data['4h'])<2:
        raise ValueError('Missing reference candle')
    c2=next((b for b in data['4h'] if b.t==close-14400),None)
    if c2 is None:
        raise ValueError('Missing sweep candle')
    event['_sweep']=c2.l if event['side']==1 else c2.h
    if 'levels' in event:
        current=event['updated']//14400*14400
        partial=[b for b in data['5m'] if current<=b.t<event['updated']]
        if current>=close and partial and partial[0].t==current:
            data['4h'].append(Bar(current,partial[0].o,max(b.h for b in partial),
                                  min(b.l for b in partial),partial[-1].c))
            event['_partial_4h']=current
        event["_context"]=context(event,data["5m"])
    row = dict(event, exchange='MEXC', name='CRT 4H', frame='4h', mid='15m',
               small='5m', close=close, market_chart=True)
    return chart(row, data)


def attachments(events):
    files = []
    for i, event in enumerate(events):
        if event.get('status') in ('Gap','Reference') or not event.get('range'):
            continue
        try:
            png = render(event)
            if len(png) <= 900_000:
                files.append((f"crt-{i+1}-{event['symbol']}.png", png))
        except Exception as error:
            logging.warning('CRT chart unavailable for %s (%s)',event.get('symbol'),type(error).__name__)
    return files


def multipart(payload, files):
    boundary = 'crt'+os.urandom(16).hex()
    parts = [(f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
              'Content-Type: application/json\r\n\r\n').encode(), payload]
    for i, (name, png) in enumerate(files):
        parts.extend([(f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="files[{i}]"; '
                       f'filename="{name}"\r\nContent-Type: image/png\r\n\r\n').encode(), png])
    parts.append(f'\r\n--{boundary}--\r\n'.encode())
    return b''.join(parts), 'multipart/form-data; boundary='+boundary
