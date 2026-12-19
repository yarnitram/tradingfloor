"""A persistent UTC boundary for explicitly reset paper journals."""


def cutoff(folder):
    marker=folder/'new_since'
    if not marker.exists():
        return 0
    value=int(marker.read_text(encoding='ascii').strip())
    if value<=0:
        raise ValueError('Invalid journal start')
    return value


def eligible(row,since):
    # A C2 which closes after a reset can qualify once C3 validates it. Never import a prior
    # confirmation just because a later replay produced a new status.
    return not since or (row['close']>=since and row['updated']>=since)
