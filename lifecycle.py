"""Build paper lifecycle summaries. No webhook credentials in receipts."""
from datetime import datetime, timedelta, timezone
import json
import re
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


def line(t):
    lv=t['levels']
    direction='Long' if t['side']==1 else 'Short'
    phases=stages(t) if 'ready' in t else [(t['status'],t['updated'])]
    stamp=datetime.fromtimestamp(t['updated'],PHT).strftime('%d %b %H:%M')
    path=' → '.join(s for s,_ in phases)
    result=f" {t['R']:+.2f}R" if 'R' in t else ''
    root=t.get('_root') or ''
    link=f' [First alert]({root})' if LINK.fullmatch(root) else ''
    return (f"**{t['symbol']} {direction}** {path}{result} · {stamp} PHT{link}\n"
            f"Entry {lv['entry']} SL {lv['sl']} TP {lv['tp']}")


def timeline(db, cohort, scope, symbol='', phase='', offset=0):
    if not re.fullmatch(r'[A-Za-z0-9_]{0,54}',symbol) or not 0<=offset<=10000000:
        raise ValueError('Invalid filters')
    if phase not in ('','Ready','Open','TP','SL','Ambiguous','Gap','Expired'):
        raise ValueError('Invalid phase')
    rows=db.execute("""SELECT p.body,d.state,d.root,d.latest FROM paper p
        LEFT JOIN delivery d ON d.scope=? AND d.symbol=p.symbol AND d.setup=p.setup
        WHERE p.k=? AND instr(p.symbol,?)>0 AND (?='' OR p.status=?)
        ORDER BY json_extract(p.body,'$.updated') DESC,p.symbol,p.setup LIMIT 26 OFFSET ?""",
        (scope,cohort,symbol.upper(),phase,phase,offset)).fetchall()
    items=[]
    for body,state,root,latest in rows[:25]:
        t=json.loads(body)
        items.append(dict(symbol=t['symbol'],side=t['side'],status=t['status'],levels=t['levels'],
                          stages=stages(t),result=t.get('R'),costs=net_trade(t),delivery=state or 'No receipt',
                          root=root if LINK.fullmatch(root or '') else None,
                          latest=latest if LINK.fullmatch(latest or '') else None))
    return dict(items=items,more=len(rows)>25)
