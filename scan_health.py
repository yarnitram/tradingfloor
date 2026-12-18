"""Rolling scanner timings. No market data or notification payloads."""
import math


def history(db, sample=None):
    db.execute("""CREATE TABLE IF NOT EXISTS scan_times(
        finished INTEGER PRIMARY KEY, duration INTEGER, cpu REAL, pairs INTEGER, failures INTEGER)""")
    if sample:
        db.execute('INSERT OR REPLACE INTO scan_times VALUES(?,?,?,?,?)', sample)
        db.execute("""DELETE FROM scan_times WHERE finished NOT IN
                      (SELECT finished FROM scan_times ORDER BY finished DESC LIMIT 288)""")
        db.commit()
    rows = db.execute('SELECT * FROM scan_times ORDER BY finished DESC LIMIT 288').fetchall()
    if not rows:
        return dict(count=0, recent=[])
    times = sorted(row[1] for row in rows)
    return dict(count=len(rows), recent=rows[:12], over=sum(t>300 for t in times),
                p95=times[math.ceil(.95*len(times))-1], mean=round(sum(times)/len(times),1))
