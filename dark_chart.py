"""Dark System Discord card from closed cached candles only."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
import logging

from PIL import Image, ImageDraw

from engine import TF, Bar
from market_history import load
from sweep_choch import closed_higher, swings
from signal_card import font, PHT, BG, PANEL, STROKE, WHITE, MUTED, GOLD, RED, GREEN, BLUE
from lifecycle import price


def frame_bars(data, frame, cutoff):
    if frame in ('2h','30m'):
        source = '1h' if frame == '2h' else '15m'
        one = [b for b in data.get(source, []) if b.t + TF[source] <= cutoff]
        bars = closed_higher(one, frame, TF[source])
    else:
        bars = data.get(frame, [])
    return [b for b in bars if b.t + TF[frame] <= cutoff]


def partial_bar(data, frame, cutoff):
    step = TF[frame]
    start = cutoff // step * step
    if cutoff == start:
        return None
    part = [b for b in data.get('5m', []) if start <= b.t and b.t + 300 <= cutoff]
    if (not part or part[0].t != start or part[-1].t + 300 != cutoff or
            any(b.t + 300 != part[i + 1].t for i, b in enumerate(part[:-1]))):
        return None
    return Bar(start, part[0].o, max(b.h for b in part), min(b.l for b in part), part[-1].c)


def render(event, root=Path('data/market-v2/candles')):
    data = load(root / (event['symbol'] + '.z'))
    frame = event['frame']
    bars = frame_bars(data, frame, event['updated'])
    if not bars:
        raise ValueError('No closed timeframe candles')
    step = TF[frame]
    start = event.get('start', event['ready'])
    selected = [b for b in bars if start - 14 * step <= b.t <= event['updated']]
    selected = selected[-48:]
    if not selected:
        raise ValueError('Setup candles have rolled out of cache')
    lv, signal = event['levels'], event['signal']
    levels = [('POINT A / 1', signal['point_a'], WHITE),
              ('BOS/IDM', signal['old'], GOLD),
              ('CHoCH / 0', signal['broken'], GOLD),
              ('0.618', signal['broken'] + .618 * (signal['point_a'] - signal['broken']), WHITE),
              ('ENTRY 0.382', lv['entry'], GREEN),
              ('STOP', lv['sl'], RED),
              ('TARGET', lv['tp'], GREEN)]
    image = Image.new('RGB', (1080, 850), BG)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((38, 35, 1042, 815), 24, PANEL, STROKE, 2)
    side = 'LONG' if event['side'] == 1 else 'SHORT'
    symbol = event['symbol'].removesuffix('_USDT')
    title = 'LTF DARK SYSTEM' if event.get('strategy') == 'ltf_dark_system' else 'DARK SYSTEM'
    draw.text((65, 60), f'{title}  /  {frame.upper()}  /  {side}', font=font(22, True), fill=GOLD)
    draw.text((65, 96), '$' + symbol, font=font(46, True), fill=WHITE)
    draw.text((1014, 80), event['status'].upper(), font=font(23, True), fill=GREEN if event['status'] in ('Ready', 'TP') else RED, anchor='ra')
    stamp = datetime.fromtimestamp(event['updated'], PHT).strftime('%d %b %Y  %H:%M PHT')
    draw.text((1014, 117), stamp, font=font(17, False), fill=MUTED, anchor='ra')
    draw.text((1014, 143), f'CLOSED {frame.upper()} CANDLES ONLY',
              font=font(14, True), fill=GOLD, anchor='ra')
    draw.rounded_rectangle((58, 164, 1022, 606), 14, '#0b1724', STROKE, 2)
    left, right, top, bottom = 83, 760, 203, 566
    candle_right=left+(right-left)*.78
    points = [value for _, value, _ in levels]
    points.extend(p for b in selected for p in (b.h, b.l))
    low, high = min(points), max(points)
    pad = (high - low or high * .01) * .08
    def y(value):
        return bottom - (value - low + pad) / (high - low + 2 * pad) * (bottom - top)
    def x(index):
        return left + (index + .5) * (candle_right - left) / len(selected)
    visible={bar.t:i for i,bar in enumerate(selected)}
    c_index=visible.get(signal.get('choch_time',event['ready']-step)//step*step)
    box_left=(min(right-12,x(c_index)+(candle_right-left)/len(selected)/2)
              if c_index is not None else None)
    for n in range(5):
        yy = top + n * (bottom - top) / 4
        draw.line((left, yy, right, yy), fill=STROKE, width=2)
    if box_left is not None:
        for end,fill,outline in ((lv['sl'],'#482630',RED),
                                 (lv['tp'],'#123b3b',GREEN)):
            upper,lower=sorted((y(lv['entry']),y(end)))
            draw.rectangle((box_left,upper,right,lower),fill=fill,outline=outline,width=2)
    candle_width = max(3, min(14, (right - left) / len(selected) * .58))
    for index, bar in enumerate(selected):
        xx = x(index)
        color = GREEN if bar.c >= bar.o else RED
        draw.line((xx, y(bar.h), xx, y(bar.l)), fill=color, width=2)
        draw.rectangle((xx - candle_width / 2, y(max(bar.o, bar.c)),
                        xx + candle_width / 2, max(y(min(bar.o, bar.c)), y(max(bar.o, bar.c)) + 2)), fill=color)
    path=[]
    for reveal,side,stamp,value in swings(bars,step):
        if reveal>event['updated'] or stamp not in visible:
            continue
        if path and path[-1][1]==side:
            if (side==-1 and value>path[-1][2]) or (side==1 and value<path[-1][2]):
                path[-1]=(visible[stamp],side,value)
        else:
            path.append((visible[stamp],side,value))
    if len(path)>1:
        draw.line([(x(i),y(value)) for i,_,value in path],fill=BLUE,width=3)
    for i,side,value in path:
        draw.ellipse((x(i)-4,y(value)-4,x(i)+4,y(value)+4),fill=BLUE)
    a_index=visible.get(signal.get('point_a_time',start)//step*step)
    if a_index is not None and c_index is not None:
        anchor=next(((i,value) for i,_,value in reversed(path) if i<a_index),None)
        points=([(x(anchor[0]),y(anchor[1]))] if anchor else [])+[
            (x(a_index),y(signal['point_a'])),(x(c_index),y(signal['broken']))]
        draw.line(points,fill=BLUE,width=3)
    labels = sorted([(y(value), name, value, color) for name, value, color in levels])
    previous = top - 44
    for index, (actual, name, value, color) in enumerate(labels):
        position = min(bottom - (len(labels) - index - 1) * 44, max(actual, previous + 44))
        previous = position
        line_left=box_left if box_left is not None and name in ('0.618','ENTRY 0.382','STOP','TARGET') else left
        draw.line((line_left, actual, right, actual), fill=color, width=2)
        draw.line((right, actual, right + 12, position), fill=color, width=2)
        draw.text((right + 19, position - 11), name, font=font(14, True), fill=color)
        draw.text((right + 19, position + 7), price(value), font=font(16, True), fill=WHITE)
    draw.text((left, 580), datetime.fromtimestamp(selected[0].t, PHT).strftime('%d %b %H:%M'), font=font(15, False), fill=MUTED)
    draw.text((right, 580), datetime.fromtimestamp(selected[-1].t + step, PHT).strftime('%d %b %H:%M'), font=font(15, False), fill=MUTED, anchor='ra')
    columns = [('POINT A', signal['point_a']), ('BOS/IDM', signal['old']),
               ('CHoCH', signal['broken']), ('ENTRY', lv['entry']),
               ('SL', lv['sl']), ('TP', lv['tp'])]
    for index, (label, value) in enumerate(columns):
        col, row = index % 3, index // 3
        xx, yy = 60 + col * 320, 630 + row * 76
        draw.text((xx, yy), label, font=font(15, True), fill=MUTED)
        draw.text((xx, yy + 23), price(value), font=font(22, True), fill=WHITE)
    draw.text((1014, 790), 'MEXC paper trading  ·  Not financial advice', font=font(14, False), fill=MUTED, anchor='ra')
    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


def attachments(events):
    files = []
    for index, event in enumerate(events):
        try:
            png = render(event)
            if len(png) <= 900_000:
                files.append((f"dark-{index + 1}-{event['symbol']}.png", png))
        except Exception as exc:
            logging.warning('Dark System chart unavailable for %s (%s)',
                            event.get('symbol'), type(exc).__name__)
    return files
