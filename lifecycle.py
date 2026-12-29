"""Build paper lifecycle summaries. No webhook credentials in receipts."""
from datetime import datetime, timedelta, timezone
import json
import re
from math import exp, log
import urllib.request
from profitability import net_trade

PHT = timezone(timedelta(hours=8))
LINK = re.compile(r'https://discord\.com/channels/\d+/\d+/\d+')
_guilds = {}


def receipt(opener, url, message):
    mid, channel = str(message.get('id')), str(message.get('channel_id'))
    if not mid.isdigit() or not channel.isdigit():
        return None
    guild = message.get('guild_id') or _guilds.get(channel)
    if not guild:
        request = urllib.request.Request(url,headers={'User-Agent':'TradingFloor/1.0'})
        with opener.open(request,timeout=5) as response:
            meta=json.load(response)
        if str(meta.get('channel_id')) != channel:
            return None
        guild = meta.get('guild_id')
    if str(guild).isdigit():
        _guilds[channel] = guild
        return f'https://discord.com/channels/{guild}/{channel}/{mid}'


def stages(t):
    rows=[('Ready',t['ready'])]
    if t.get('fill') is not None:
        rows.append(('Entry filled',t['fill']))
    if t['status'] not in ('Ready','Open'):
        rows.append((t['status'],t['updated']))
    return rows


def price(value):
    return format(value,'.9g')


def timeframe(t):
    frame=t.get('frame') or t.get('id','').split('-')[0]
    return frame if frame in ('4h','1d') else '4h'


def reward(t):
    lv=t['levels']
    risk=abs(lv['sl']-lv['entry'])
    return f"1 : {abs(lv['tp']-lv['entry'])/risk:.2f}" if risk else 'N/A'


def retrace(t):
    sig=t.get('signal') or {}
    if 'origin' in sig and 'wick' in sig:
        if (timeframe(t)=='4h' or 'tp2' in t.get('levels',{})) and sig['origin']>0 and sig['wick']>0:
            return exp(log(sig['wick'])+.618*(log(sig['origin'])-log(sig['wick'])))
        return sig['wick']+.618*(sig['origin']-sig['wick'])


def explanation(t):
    frame=timeframe(t)
    small='15m' if frame=='1d' else '5m'
    long=t['side']==1
    lv=t['levels']
    sig=t.get('signal') or {}
    bounds=t.get('range')
    lines=[]
    if bounds:
        edge='low' if long else 'high'
        lines.append(f"The {frame.upper()} candle swept the {edge} at {price(bounds[0 if long else 1])} and closed inside the range.")
    if 'broken' in sig:
        cross='above' if long else 'below'
        scope='external ' if sig.get('structure')=='external' else ''
        lines.append(f"{small} {scope}{sig['kind']} {cross} {price(sig['broken'])} confirmed the setup.")
    else:
        lines.append('The original structure break was not recorded.')
    target=f"TP1 at {price(lv['tp'])}"
    if 'tp2' in lv:
        target+=f" · TP2 at C1 {'high' if long else 'low'} {price(lv['tp2'])}"
    lines.append(f"0.382 entry at {price(lv['entry'])} · Stop at {price(lv['sl'])} · {target}")
    return lines


def line(t):
    if t.get('strategy') in ('dark_system','ltf_dark_system'):
        lv=t['levels']
        direction='LONG' if t['side']==1 else 'SHORT'
        symbol='$'+t['symbol'].removesuffix('_USDT')
        stamp=datetime.fromtimestamp(t['updated'],PHT).strftime('%d %b %H:%M')
        result=f" {t['R']:+.2f}R" if 'R' in t else ''
        signal=t['signal']
        risk=abs(lv['entry']-lv['sl'])
        rr=abs(lv['tp']-lv['entry'])/risk if risk else 0
        start=datetime.fromtimestamp(signal.get('point_a_time',t['start']),PHT).strftime('%d %b %H:%M')
        ready=datetime.fromtimestamp(t['ready'],PHT).strftime('%d %b %H:%M')
        fill=(f" · Filled {datetime.fromtimestamp(t['fill'],PHT).strftime('%d %b %H:%M')} PHT"
              if t.get('fill') else '')
        note={'Ready':'Waiting for the 0.382 limit entry.',
              'Open':'Limit entry filled; tracking stop and target.',
              'TP':'Paper target reached.', 'SL':'Paper stop reached.',
              'Expired':'Limit entry was not filled before expiry.',
              'Ambiguous':f"Stop and target ordering cannot be resolved from this {t['frame'].upper()} candle.",
              'Gap':'A candle gap prevented reliable status tracking.'}.get(t['status'],'')
        is_ltf=t['strategy']=='ltf_dark_system'
        title='LTF Dark System' if is_ltf else 'Dark System'
        page='ltf' if is_ltf else 'sweep'
        structure=(f"A {price(signal['point_a'])} at {start} · B {price(signal['broken'])} broken at {ready} PHT"
                   f" · prior BOS {price(signal['idm'])} becomes IDM"
                   if signal.get('structure_rule')=='external-range-v1' else
                   f"Point A {price(signal['point_a'])} at {start} · BOS/IDM {price(signal['old'])} · CHoCH {price(signal['broken'])} at {ready} PHT")
        return (f"**{title} · {direction} {symbol} · {t['frame'].upper()}** · {t['status']}{result} · {stamp} PHT\n"
                f"{structure}\n"
                f"Entry {price(lv['entry'])} (limit) · SL {price(lv['sl'])} · TP {price(lv['tp'])} · R:R 1 : {rr:.2f}{fill}\n"
                f"{note} · [Chart and paper journal](https://13.229.106.189/{page})")
    frame=timeframe(t)
    mid,small=('1h','15m') if frame=='1d' else ('15m','5m')
    sweep=''
    if '_sweep' in t:
        sweep=' · Sweep '+('low ' if t['side']==1 else 'high ')+price(t['_sweep'])
    if 'levels' not in t:
        status=t['status']
        symbol=t['symbol'].removesuffix('_USDT')
        direction='WATCH' if t['side']==0 else 'LONG' if t['side']==1 else 'SHORT'
        low,high=t['range']
        stamp=datetime.fromtimestamp(t['updated'],PHT).strftime('%d %b %H:%M')
        ratio=f" · Body {t['atr']:.4f}× ATR" if t.get('atr') is not None else ''
        note=(f'Closed {frame.upper()} reference; watching the next candle for a range sweep.' if status=='Reference'
              else 'Range swept and a closed 5m candle returned inside the C1 body; C2 is still forming.' if status=='Swept'
              else f'C2 and C3 closed inside C1 body. Waiting for a {small} entry setup.' if status=='Confirmed'
              else 'Both C1 extremes were swept before entry; CRT rejected.' if status=='Failed CRT'
              else 'Entry window closed without a valid setup.')
        link=t.get('_root') or ''
        ref=f' [First alert]({link})' if LINK.fullmatch(link) else ''
        body=(f" · C1 body {price(t['body'][0])} – {price(t['body'][1])}"
              f" · Return close {price(t['_return'])}" if status=='Swept' and 'body' in t else '')
        return (f"**{direction} $"+symbol+f" · {frame.upper()} CRT** · {status} · {stamp} PHT{ref}\n"
                f"Range {price(low)} – {price(high)}{ratio}{sweep}{body} · {note}")
    lv=t['levels']
    direction='LONG' if t['side']==1 else 'SHORT'
    phases=stages(t) if 'ready' in t else [(t['status'],t['updated'])]
    stamp=datetime.fromtimestamp(t['updated'],PHT).strftime('%d %b %H:%M')
    path=' → '.join(s for s,_ in phases)
    result=f" {t['R']:+.2f}R" if 'R' in t else ''
    root=t.get('_root') or ''
    link=f' [First alert]({root})' if LINK.fullmatch(root) else ''
    symbol='$'+t['symbol'].removesuffix('_USDT')
    lines=[f"**{direction} {symbol} · {frame.upper()} CRT** · {path}{result} · {stamp} PHT{link}",
           f"Entry {price(lv['entry'])} (limit) · SL {price(lv['sl'])} · TP1 {price(lv['tp'])}"+
           (f" · TP2 {price(lv['tp2'])} (C1 {'high' if t['side']==1 else 'low'})" if 'tp2' in lv else '')+
           f" · R:R {reward(t)}"]
    if t.get('first_target'):
        lines.append('First target touched: '+t['first_target']+
                     (f" · TP2 touched {datetime.fromtimestamp(t['tp2_hit'],PHT).strftime('%d %b %H:%M')} PHT" if t.get('tp2_hit') else ''))
    if t['status']=='Failed CRT':
        lines.append('Both C1 extremes were swept before entry. Setup rejected without a fill.')
    if t['status']=='TP2 hit':
        lines.append('C1 boundary touched. The paper trade remains open; TP1 is the full exit.')
    if t.get('range'):
        lines.extend(explanation(t)[:-1])
        low,high=t['range']
        atr=f" · Body {t['atr']:.4f}× ATR" if t.get('atr') is not None else ''
        lines.append(f"📏 CRT {price(low)} – {price(high)}{atr}{sweep}")
    level=retrace(t)
    if level is not None:
        lines.append(f"🔎 0.618 reference {price(level)} · Active entry 0.382")
    if t.get('_context'):
        lines.append(t['_context'])
    bias=t.get('bias') or {}
    if bias:
        expected='Bullish' if t['side']==1 else 'Bearish'
        frames=(frame,mid,small)
        count=sum(bias.get(tf)==expected for tf in frames)
        tags=' · '.join(tf.upper()+' '+bias.get(tf,'N/A') for tf in frames)
        lines.append(f"🧭 Bias at Ready · {tags} ({count}/3 aligned)")
        if bias.get(frame) in ('Bullish','Bearish') and bias[frame]!=expected:
            lines.append(f'⚠️ Against the {frame.upper()} bias at confirmation')
    if isinstance(t.get('zones'),dict):
        lines.append(f'{mid} zones · '+(', '.join(t['zones']) or 'None'))
    return '\n'.join(lines)


def timeline(db, cohort, scope, symbol='', phase='', offset=0):
    if not re.fullmatch(r'[A-Za-z0-9_]{0,54}',symbol) or not 0<=offset<=10000000:
        raise ValueError('Invalid filters')
    if phase not in ('','Ready','Open','TP','SL','Ambiguous','Gap','Expired','Failed CRT'):
        raise ValueError('Invalid phase')
    import discord_routes as routing
    scopes=scope if isinstance(scope,dict) else {routing.DEFAULT:scope}
    rows=db.execute("""SELECT p.body,d.state,d.root,d.latest FROM paper p
        LEFT JOIN delivery d ON d.scope=? AND d.symbol=p.symbol AND d.setup=p.setup
        WHERE p.k=? AND instr(p.symbol,?)>0 AND (?='' OR p.status=?)
        ORDER BY json_extract(p.body,'$.updated') DESC,p.symbol,p.setup LIMIT 26 OFFSET ?""",
        (scopes.get(routing.DEFAULT),cohort,symbol.upper(),phase,phase,offset)).fetchall()
    items=[]
    for body,state,root,latest in rows[:25]:
        t=json.loads(body)
        bucket=routing.scope_for(t,scopes)
        if bucket and bucket!=scopes.get(routing.DEFAULT):
            receipt_row=db.execute('SELECT state,root,latest FROM delivery WHERE scope=? AND symbol=? AND setup=?',
                                   (bucket,t['symbol'],t['id'])).fetchone()
            if receipt_row:
                state,root,latest=receipt_row
        items.append(dict(symbol=t['symbol'],side=t['side'],status=t['status'],levels=t['levels'],
                          stages=stages(t),result=t.get('R'),first_target=t.get('first_target'),
                          tp2_hit=t.get('tp2_hit'),costs=net_trade(t),delivery=state or 'No receipt',
                          root=root if LINK.fullmatch(root or '') else None,
                          latest=latest if LINK.fullmatch(latest or '') else None))
    return dict(items=items,more=len(rows)>25)
