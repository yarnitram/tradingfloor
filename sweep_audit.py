"""Read-only replay of the separate sweep/CHoCH paper strategy."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json

from market_history import load
from paper_journal import advance
from profitability import net_trade
from sweep_choch import scan, sources


def replay_symbol(symbol, five, higher=None):
    if not five:
        return []
    now=five[-1].t+300
    rows=[]
    candles=sources(five,now,higher)
    for candidate in scan(five,now,higher):
        trade=dict(candidate,symbol=symbol,cursor=candidate['ready'])
        advance(trade,candles[candidate['frame']],now)
        rows.append(trade)
    return rows


def audit(root, symbols):
    root=Path(root)
    counts=Counter()
    frames=defaultdict(Counter)
    gross=net=0.0
    samples=[]
    used=unavailable=0
    for symbol in symbols:
        try:
            data=load(root/'candles'/(symbol+'.z'))
            five=data['5m']
            rows=replay_symbol(symbol,five,data)
        except (KeyError,OSError,ValueError):
            unavailable+=1
            continue
        used+=1
        for row in rows:
            status=row['status']
            counts[status]+=1
            frames[row['frame']][status]+=1
            if status in ('TP','SL'):
                gross+=row['R']
                net+=net_trade(row)['netR']
            if len(samples)<8 and status in ('TP','SL','Open'):
                samples.append({k:row[k] for k in ('symbol','frame','side','status','ready','updated')})
    return dict(markets=used,unavailable=unavailable,setups=sum(counts.values()),
                counts=dict(sorted(counts.items())),
                frames={k:dict(sorted(v.items())) for k,v in sorted(frames.items())},
                gross_R=round(gross,3),estimated_net_R=round(net,3),samples=samples,
                note='Cached timeframe window only; this is a short retrospective sample, not the forward journal.')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',default='data/market-v2')
    args=parser.parse_args()
    root=Path(args.root)
    symbols=json.loads((root/'universe.json').read_text())['symbols']
    print(json.dumps(audit(root,symbols),separators=(',',':')))


if __name__=='__main__':
    main()
