"""A persistent UTC boundary for explicitly reset paper journals."""
import os
import time


def activation(folder, name):
    """Persist the first start of a changed rule, without moving it on restart."""
    if not name.isidentifier():
        raise ValueError('Invalid activation name')
    marker = folder / f'new_since_{name}'
    if not marker.exists():
        temporary = folder / f'.new_since_{name}.{os.getpid()}.tmp'
        temporary.write_text(str(int(time.time())), encoding='ascii')
        os.replace(temporary, marker)
    value = int(marker.read_text(encoding='ascii').strip())
    if value <= 0:
        raise ValueError('Invalid activation time')
    return value


def cutoff(folder, frame=None):
    markers=[folder/'new_since']
    if frame:
        markers.append(folder/f'new_since_{frame}')
    values=[]
    for marker in markers:
        if marker.exists():
            value=int(marker.read_text(encoding='ascii').strip())
            if value<=0:
                raise ValueError('Invalid journal start')
            values.append(value)
    return max(values,default=0)


def eligible(row,since):
    # Rebuild only setups whose first Potential sweep happened after the reset.
    # A late Ready/Open transition cannot revive an older C1/C2 sequence.
    potential=next((t for status,t in row.get('events',[]) if status=='Potential'),
                   row['close'])
    return not since or (potential>=since and row['close']>=since and row['updated']>=since)
