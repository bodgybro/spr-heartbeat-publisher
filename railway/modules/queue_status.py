"""Read-only sanitized queue status CLI; never creates a missing database."""
import json,pathlib,sqlite3,sys
from contextlib import closing

def read_status(path):
    path=pathlib.Path(path)
    if not path.is_file() or path.is_symlink():return {"available":False}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        counts={k:0 for k in ("pending","running","retry","done","failed")}
        for row in db.execute("SELECT state,count(*) AS n FROM jobs GROUP BY state"):
            if row["state"] in counts:counts[row["state"]]=row["n"]
        events=[dict(r) for r in db.execute("SELECT at,date,role,event,attempts,error_code FROM events ORDER BY id DESC LIMIT 100")]
        return {"available":True,"counts":counts,"events":events}

if __name__=="__main__":
    if len(sys.argv)!=1:raise SystemExit("Usage: queue_status.py")
    print(json.dumps(read_status("/data/spr-index-queue-v2.sqlite"),separators=(",",":")))
