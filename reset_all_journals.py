"""Start every Market Watch paper journal fresh while preserving candle history.

Run with tfmarket stopped. A private SQLite backup is made before any change.
"""
import argparse
import os
import shutil
import sqlite3
import time
from pathlib import Path


def reset(state, backup, now=None):
    state, backup = Path(state), Path(backup)
    source = state / 'signals.db'
    if not source.is_file() or backup.exists() or source.resolve() == backup.resolve():
        raise ValueError('Source must exist and backup must be a new, separate path')
    now = int(time.time() if now is None else now)
    if now <= 0:
        raise ValueError('Invalid reset time')
    db = sqlite3.connect(source, timeout=2)
    try:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Source database failed integrity check')
        tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {'paper', 'cohorts', 'transitions', 'delivery', 'latest'}
        if not required <= tables:
            raise ValueError(f'Missing journal tables: {sorted(required - tables)}')
        before = {table: db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
                  for table in sorted(required)}
        backup.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            copy = sqlite3.connect(backup)
            try:
                db.backup(copy)
                if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Backup failed integrity check')
            finally:
                copy.close()
        except BaseException:
            backup.unlink(missing_ok=True)
            raise
        for name in ('new_since', 'new_since_4h', 'new_since_1d'):
            marker = state / name
            if marker.exists():
                shutil.copy2(marker, backup.with_name(backup.name + '-' + name))
        db.execute('BEGIN EXCLUSIVE')
        for table in sorted(required):
            db.execute(f'DELETE FROM {table}')
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
    marker = state / 'new_since'
    temporary = state / '.new_since.tmp'
    temporary.write_text(str(now), encoding='ascii')
    os.replace(temporary, marker)
    for frame in ('4h', '1d'):
        old = state / f'new_since_{frame}'
        if old.exists():
            old.unlink()
    return {'removed': before, 'cutoff': now, 'backup': str(backup)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--backup', type=Path, required=True)
    parser.add_argument('--execute', action='store_true', required=True)
    args = parser.parse_args()
    print(reset(args.state, args.backup))
