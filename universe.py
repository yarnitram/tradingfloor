"""Active, USDT-settled perpetual contracts. Only public MEXC data."""
import json
import re
import time
from pathlib import Path
from feeds import get

DIRECTORY = 'https://api.mexc.com/api/v1/contract/detail/country'


def symbols(payload):
    if payload.get('success') is not True or not isinstance(payload.get('data'), list):
        raise ValueError('contract discovery failed')
    active = set()
    for row in payload['data']:
        if (row['state'], row['futureType'], row['settleCoin']) != (0, 1, 'USDT'):
            continue
        name = row['symbol']
        if not re.fullmatch('[A-Za-z0-9]{1,48}_USDT', name):
            raise ValueError('unexpected contract symbol')
        active.add(name)
    if not active:
        raise ValueError('empty contract directory')
    return active


def write_json(path, body):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(body, allow_nan=False, separators=(',', ':')), encoding='utf8')
    tmp.replace(path)


def refresh(path):
    previous = json.loads(path.read_text()) if path.exists() else {}
    old = set(previous.get('symbols', []))
    current = symbols(get(DIRECTORY))
    stamp = int(time.time())
    new = dict(asof=stamp, symbols=sorted(current), added=sorted(current-old),
               removed=sorted(old-current))
    if current != old:
        new['changed'] = stamp
    else:
        for key in ('changed','added','removed'):
            new[key] = previous.get(key, new.get(key))
    write_json(path, new)
    return new


if __name__ == '__main__':
    path = Path('data/universe.json')
    path.parent.mkdir(exist_ok=True)
    print(len(refresh(path)['symbols']), 'enabled USDT perpetuals')
