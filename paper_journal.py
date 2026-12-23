"""Forward paper journal for MEXC 4h. One SQLite writer."""
import hashlib
import json
import os
import re
import urllib.request
import market_charts
import dark_chart
import profitability
import lifecycle
import logging
import urllib.error

from engine import hit, opposite_sweep


def initialize(db, cfg, now, frame='4h'):
    key = 'MEXC/' + frame + '/' + hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
    db.execute('CREATE TABLE IF NOT EXISTS cohorts(k TEXT PRIMARY KEY, started INTEGER)')
    db.execute('INSERT OR IGNORE INTO cohorts VALUES (?,?)', (key, now))
    db.execute("""CREATE TABLE IF NOT EXISTS paper(
        k TEXT, symbol TEXT, setup TEXT, status TEXT, cursor INTEGER,
        body TEXT, PRIMARY KEY(k,symbol,setup))""")
    db.execute("CREATE INDEX IF NOT EXISTS paper_recent ON paper(k,json_extract(body,'$.updated') DESC)")
    db.commit()
    return key, db.execute('SELECT started FROM cohorts WHERE k=?', (key,)).fetchone()[0]


def advance(trade, bars, now):
    lv, d = trade['levels'], trade['side']
    step=trade.get('step',300)
    # Reconcile Ready rows created before the two-sided rejection rule existed.
    if trade['status']=='Ready' and trade.get('range'):
        for b in bars:
            if trade['ready']<=b.t<trade['cursor'] and b.t+300<=now and opposite_sweep(b,trade['range'],d):
                trade.update(status='Failed CRT',updated=b.t+300)
                return
    for b in bars:
        if b.t < trade['cursor'] or b.t + step > now:
            continue
        if b.t != trade['cursor']:
            trade.update(status='Gap', updated=now)
            break
        end = b.t + step
        trade['cursor'] = end
        already_open = trade['status'] == 'Open'
        if trade['status'] == 'Ready':
            if b.t >= trade['expires']:
                trade.update(status='Expired', updated=trade['expires'])
                break
            if trade.get('range') and opposite_sweep(b,trade['range'],d):
                trade.update(status='Failed CRT', updated=end)
                break
            if not hit(b, lv['entry'], d):
                if end >= trade['expires']:
                    trade.update(status='Expired', updated=end)
                    break
                continue
            trade.update(status='Open', fill=end, updated=end)
        stop, win = hit(b, lv['sl'], d), hit(b, lv['tp'], -d)
        tp2 = already_open and 'tp2' in lv and hit(b, lv['tp2'], -d)
        tp2_uncertain=bool(tp2 and stop)
        if tp2 and (stop or (win and not 0<d*(lv['tp2']-lv['entry'])<d*(lv['tp']-lv['entry']))):
            # Do not claim a TP2 milestone after the full exit, or when
            # an opposing stop in the same candle makes ordering unknown.
            tp2=False
        if tp2 and 'tp2_hit' not in trade:
            trade['tp2_hit'] = end
        if tp2_uncertain and 'first_target' not in trade:
            trade['first_target']='Same candle; order unknown'
        if already_open and (win or tp2) and 'first_target' not in trade:
            if stop and win:
                trade['first_target']='Same candle; order unknown'
            elif win and tp2:
                distance1=d*(lv['tp']-lv['entry'])
                distance2=d*(lv['tp2']-lv['entry'])
                trade['first_target'] = ('TP2' if 0<distance2<distance1 else
                                         'TP1' if 0<distance1<distance2 else
                                         'Same candle; order unknown')
            else:
                trade['first_target']='TP1' if win else 'TP2'
        if stop or win:
            if win and (stop or trade['fill'] == end):
                trade.update(status='Ambiguous', updated=end)
            else:
                risk = abs(lv['sl'] - lv['entry'])
                trade.update(status='SL' if stop else 'TP', updated=end,
                             R=-1 if stop else abs(lv['tp'] - lv['entry']) / risk)
            break


def record(db, cohort, sym, candidates, bars, now):
    key, start = cohort
    events = []
    for s in candidates:
        if s['ready'] < start:
            continue
        t = dict(s, symbol=sym, status='Ready', cursor=s['ready'], updated=s['ready'])
        if db.execute('INSERT OR IGNORE INTO paper VALUES (?,?,?,?,?,?)',
                      (key,sym,s['id'],'Ready',t['cursor'],json.dumps(t))).rowcount:
            events.append(t)
    for body, in db.execute("""SELECT body FROM paper WHERE k=? AND symbol=?
                               AND status IN ('Ready','Open')""", (key,sym)).fetchall():
        t = json.loads(body)
        previous = t['status']
        previous_tp2=t.get('tp2_hit')
        advance(t,bars[t['frame']] if isinstance(bars,dict) else bars,now)
        db.execute('UPDATE paper SET status=?, cursor=?, body=? WHERE k=? AND symbol=? AND setup=?',
                   (t['status'],t['cursor'],json.dumps(t),key,sym,t['id']))
        if t.get('tp2_hit') and not previous_tp2:
            milestone=dict(t,status='TP2 hit',updated=t['tp2_hit'])
            milestone.pop('R',None)
            events.append(milestone)
        if t['status'] != previous:
            if previous=='Ready' and 'fill' in t and t['status']!='Open':
                opened=dict(t,status='Open',updated=t['fill'])
                opened.pop('R',None)
                events.append(opened)
            events.append(t)
    return events


def breakdown(db, key):
    groups = {name:{} for name in ('direction','atr','session','pair')}
    for body, in db.execute('SELECT body FROM paper WHERE k=?',(key,)):
        t=json.loads(body)
        symbol,state,side,ready,atr=t['symbol'],t['status'],t['side'],t['ready'],t.get('atr')
        costs=profitability.net_trade(t)
        hour = ready // 3600 % 24
        session = ('Asia 00–08','Europe 08–16','Americas 16–24')[hour // 8]
        band = ('Unknown' if atr is None else '< 1×' if atr < 1 else
                '1 to < 1.5×' if atr < 1.5 else '1.5 to < 2×' if atr < 2 else '≥ 2×')
        labels = dict(direction='Long' if side == 1 else 'Short', atr=band,
                      session=session, pair=symbol)
        for dimension, label in labels.items():
            row = groups[dimension].setdefault(label,dict(label=label,total=0,TP=0,SL=0,gross=0,net=0))
            row['total'] += 1
            if state in ('TP','SL'):
                row[state] += 1
                row['gross'] += t['R']
                row['net'] += costs['netR']
    for dimension, rows in groups.items():
        for row in rows.values():
            n = row['TP'] + row['SL']
            row.update(closed=n, rate=round(100*row['TP']/n,2) if n else None,
                       average=round(row['gross']/n,3) if n else None,
                       gross=round(row['gross'],2),net=round(row['net'],5) if n else None)
        groups[dimension] = sorted(rows.values(),key=lambda r:(-r['closed'],-r['total'],r['label']))
    return groups


def report(db, cohort, now):
    key = cohort[0]
    counts = dict(db.execute('SELECT status,count(*) FROM paper WHERE k=? GROUP BY status', (key,)))
    stale, gross = db.execute("""
        SELECT count(*) FILTER (WHERE status IN ('Ready','Open') AND
            cursor + coalesce(json_extract(body,'$.step'),300) < ?),
               total(json_extract(body,'$.R')) FROM paper WHERE k=?""", (now-900,key)).fetchone()
    recent = [json.loads(row[0]) for row in db.execute("""
        SELECT body FROM paper WHERE k=? ORDER BY json_extract(body,'$.updated') DESC LIMIT 50""", (key,))]
    profit=profitability.performance(json.loads(row[0]) for row in db.execute(
        "SELECT body FROM paper WHERE k=? AND status IN ('TP','SL') ORDER BY symbol,setup",(key,)))
    closed = counts.get('TP',0) + counts.get('SL',0)
    return dict(start=cohort[1], counts=counts, stale=stale, gross=round(gross,2),
                rate=round(100*counts.get('TP',0)/closed,2) if closed else None,
                recent=recent, groups=breakdown(db,key),profit=profit)


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def digest(events, now, last, receipts=None, *, destination='TFMARKET_DISCORD_WEBHOOK'):
    url = os.getenv(destination,'')
    if not url:
        return 'Off'
    if not re.fullmatch(r'https://discord\.com/api/webhooks/\d+/[\w.-]+',url):
        return 'Invalid configuration'
    fresh = {(t['symbol'],t['id']):t for t in events if now-600 <= t['updated'] <= now}
    if not fresh:
        return last
    items = [dict(t) for t in list(fresh.values())[:8]]
    try:
        files = (dark_chart.attachments(items) if destination in
                 ('TFMARKET_DARK_WEBHOOK','TFMARKET_DARK_JOURNAL_WEBHOOK',
                  'TFMARKET_LTF_DARK_WEBHOOK')
                 else market_charts.attachments(items))
        lines=[lifecycle.line(t) for t in items]
        lines.append('Trading Floor · MEXC paper trading · Not financial advice.')
        payload = json.dumps(dict(content='\n\n'.join(lines),allowed_mentions={'parse':[]})).encode()
        body, mime = market_charts.multipart(payload, files) if files else (payload,'application/json')
        def post(data, content_type):
            req = urllib.request.Request(url+'?wait=true',data,{'Content-Type':content_type,'User-Agent':'TradingFloor/1.0'})
            opener=urllib.request.build_opener(Direct())
            with opener.open(req,timeout=12) as res:
                if not 200 <= res.status < 300:
                    return 'Failed'
                if receipts is not None:
                    try:
                        link=lifecycle.receipt(opener,url,json.load(res))
                        if link:
                            receipts.append(link)
                    except Exception:
                        logging.warning('Discord accepted the update without a usable link')
                return 'Sent'
        try:
            status = post(body,mime)
            if files and status == 'Sent':
                logging.getLogger('tfmarket.charts').info('Delivered %d paper charts',len(files))
            return status
        except urllib.error.HTTPError as error:
            if not files or error.code not in (400,413):
                raise
            error.close()
            return post(payload,'application/json')
    except urllib.error.HTTPError as exc:
        exc.close()
        return 'Rate limited' if exc.code == 429 else 'Failed'
    except Exception:
        return 'Failed'
