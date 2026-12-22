"""Reset both CRT paper journals while preserving Dark System and candle caches.

Run only while tfmarket is stopped. The SQLite backup is written before any
records change. Existing Discord messages and sent receipts are retained.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

import daily_crt
from market_monitor import CONFIG


def cohort_key(frame, cfg):
    digest=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
    return f'MEXC/{frame}/{digest}'


def reset(db_path, state, backup_path, now=None):
    db_path,state,backup_path=Path(db_path),Path(state),Path(backup_path)
    if not db_path.is_file() or backup_path.exists() or db_path.resolve()==backup_path.resolve():
        raise ValueError('Database must exist and backup path must be new and separate')
    if state.resolve()!=db_path.parent.resolve():
        raise ValueError('State folder must contain the journal database')
    now=int(time.time()) if now is None else int(now)
    if now<=0:
        raise ValueError('Invalid reset time')
    db=sqlite3.connect(db_path,timeout=2)
    try:
        keys={cohort_key('4h',CONFIG),cohort_key('1d',daily_crt.CONFIG)}
        cohorts={k for k, in db.execute('SELECT k FROM cohorts')}
        if not keys<=cohorts:
            raise ValueError('Current CRT cohorts are missing')
        for key, in db.execute("SELECT k FROM cohorts WHERE k LIKE 'MEXC/1d/%'"):
            keys.add(key)
        for key, in db.execute("SELECT DISTINCT k FROM paper WHERE setup LIKE '4h-%'"):
            keys.add(key)
        for key in keys:
            setups=[s for s, in db.execute('SELECT setup FROM paper WHERE k=?',(key,))]
            expected='1d-' if key.startswith('MEXC/1d/') else '4h-'
            if not all(s.startswith(expected) for s in setups):
                raise ValueError(f'Mixed strategy cohort: {key[-8:]}')
        before=db.execute('SELECT count(*) FROM paper WHERE k IN ('+
                          ','.join('?' for _ in keys)+')',tuple(keys)).fetchone()[0]
        dark_before=db.execute("SELECT count(*) FROM paper WHERE setup LIKE 'sweep-%'").fetchone()[0]
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('Source database failed integrity check')
        backup_path.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(backup_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
        try:
            backup=sqlite3.connect(backup_path)
            try:
                db.backup(backup)
                if backup.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                    raise ValueError('Backup failed integrity check')
            finally:
                backup.close()
        except BaseException:
            backup_path.unlink(missing_ok=True)
            raise
        db.execute('BEGIN EXCLUSIVE')
        db.execute('DELETE FROM paper WHERE k IN ('+
                   ','.join('?' for _ in keys)+')',tuple(keys))
        db.execute('DELETE FROM cohorts WHERE k IN ('+
                   ','.join('?' for _ in keys)+')',tuple(keys))
        db.execute("DELETE FROM transitions WHERE setup LIKE '4h-%' OR setup LIKE '1d-%'")
        db.execute("""UPDATE delivery SET state='Suppressed'
                      WHERE (setup LIKE '4h-%' OR setup LIKE '1d-%')
                      AND state IN ('Queued','Sending')""")
        for symbol,body in db.execute('SELECT symbol,body FROM latest').fetchall():
            row=json.loads(body)
            row['active']=[]
            if isinstance(row.get('daily'),dict):
                row['daily']['active']=[]
            db.execute('UPDATE latest SET body=? WHERE symbol=?',(json.dumps(row),symbol))
        if db.execute("SELECT count(*) FROM paper WHERE setup LIKE 'sweep-%'").fetchone()[0]!=dark_before:
            raise ValueError('Dark System paper row count changed')
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
    for frame in ('4h','1d'):
        marker=state/f'new_since_{frame}'
        temporary=state/f'.new_since_{frame}.tmp'
        temporary.write_text(str(now),encoding='ascii')
        os.replace(temporary,marker)
    return dict(removed=before,dark_preserved=dark_before,cutoff=now,
                backup=str(backup_path))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',type=Path,required=True)
    parser.add_argument('--backup',type=Path,required=True)
    parser.add_argument('--execute',action='store_true',required=True)
    args=parser.parse_args()
    print(json.dumps(reset(args.state/'signals.db',args.state,args.backup)))
