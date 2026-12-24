"""Separate lower-timeframe Dark System paper signals using body-close breaks."""
from engine import TF
from sweep_choch import closed_higher, scan_frame

FRAMES=('3m','5m','15m','30m')
JOURNAL_FRAMES=('5m','15m','30m')  # Keep pre-3m paper positions advancing.


def sources(data,now):
    fifteen=[b for b in data.get('15m',[]) if b.t+TF['15m']<=now]
    return {
        '3m':[b for b in data.get('3m',[]) if b.t+TF['3m']<=now],
        '5m':[b for b in data.get('5m',[]) if b.t+TF['5m']<=now],
        '15m':fifteen,
        '30m':closed_higher(fifteen,'30m',TF['15m']),
    }


def scan(data,now,candles=None):
    candles=candles if candles is not None else sources(data,now)
    return [candidate for frame in FRAMES for candidate in
            scan_frame([],frame,now,candles[frame],break_mode='body-close')]


def forward(candidates,three_since):
    """Do not retrospectively create 3m paper setups before activation."""
    return [c for c in candidates if c['frame']!='3m' or c['ready']>=three_since]
