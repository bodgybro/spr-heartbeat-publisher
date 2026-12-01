"""Independent private indexing queue. Stores dates, roles, hashes and safe event codes only."""
from contextlib import contextmanager
from datetime import date
import fcntl, os, pathlib, re, sqlite3, threading, time, uuid
from zoneinfo import ZoneInfo

class IndexQueue:
    def __init__(self,path,clock=time.time,max_attempts=8):
        self.path=pathlib.Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.clock=clock;self.max_attempts=max_attempts
        fd=os.open(self.path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);os.close(fd)
        os.chmod(self.path,0o600)
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(
                date TEXT NOT NULL, role TEXT NOT NULL, sha TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN('pending','running','retry','done','failed')),
                attempts INTEGER NOT NULL DEFAULT 0,next_at REAL NOT NULL,
                token TEXT,updated REAL NOT NULL,error_code TEXT,
                PRIMARY KEY(date,role));
            CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(state,next_at);
            CREATE TABLE IF NOT EXISTS events(
                id INTEGER PRIMARY KEY AUTOINCREMENT,at REAL NOT NULL,
                date TEXT NOT NULL,role TEXT NOT NULL,event TEXT NOT NULL,
                attempts INTEGER NOT NULL,error_code TEXT);
            """)
    @contextmanager
    def db(self):
        conn=sqlite3.connect(self.path,timeout=20,isolation_level=None)
        conn.row_factory=sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=20000")
            yield conn
        finally:conn.close()
    @staticmethod
    def validate(job):
        d=str(job.get("date",""));r=str(job.get("role",""));s=str(job.get("sha",""))
        if not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",d) or date.fromisoformat(d).isoformat()!=d or r not in ("driver","guard") or not re.fullmatch(r"[a-f0-9]{64}",s):
            raise ValueError("Invalid indexing job")
        return d,r,s
    def event(self,db,d,r,event,attempts=0,error=None):
        db.execute("INSERT INTO events(at,date,role,event,attempts,error_code) VALUES(?,?,?,?,?,?)",(self.clock(),d,r,event,attempts,error))
        db.execute("DELETE FROM events WHERE id <= (SELECT COALESCE(MAX(id),0)-500 FROM events)")
    def enqueue(self,jobs):
        jobs=[self.validate(job) for job in jobs]
        now=self.clock()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM jobs WHERE state='done' AND updated<?",(now-30*86400,))
                for d,r,s in jobs:
                    prev=db.execute("SELECT sha,state FROM jobs WHERE date=? AND role=?",(d,r)).fetchone()
                    if prev and prev["sha"]==s and prev["state"] in ("pending","retry","running"):continue
                    if not prev and db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]>=1000:
                        raise RuntimeError("Index queue capacity exceeded")
                    db.execute("""INSERT INTO jobs(date,role,sha,state,next_at,updated) VALUES(?,?,?,'pending',?,?)
                        ON CONFLICT(date,role) DO UPDATE SET sha=excluded.sha,state='pending',attempts=0,next_at=excluded.next_at,token=NULL,updated=excluded.updated,error_code=NULL""",(d,r,s,now,now))
                    self.event(db,d,r,"queued")
                db.execute("COMMIT")
            except BaseException:db.execute("ROLLBACK");raise
    def recover(self):
        # Caller holds the cross-process worker lock; running rows are abandoned.
        now=self.clock()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                rows=db.execute("SELECT date,role,attempts FROM jobs WHERE state='running'").fetchall()
                for row in rows:
                    db.execute("UPDATE jobs SET state='retry',next_at=?,token=NULL,updated=? WHERE date=? AND role=?",(now,now,row["date"],row["role"]))
                    self.event(db,row["date"],row["role"],"recovered",row["attempts"])
                db.execute("COMMIT")
            except BaseException:db.execute("ROLLBACK");raise
    def claim(self):
        now=self.clock();today=date.fromtimestamp(now).isoformat()
        # Sydney clock drives operational priority, independent of host timezone.
        from datetime import datetime
        today=datetime.fromtimestamp(now,ZoneInfo("Australia/Sydney")).date().isoformat()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row=db.execute("""SELECT * FROM jobs WHERE state IN('pending','retry') AND next_at<=?
                    ORDER BY CASE WHEN date>? THEN 0 WHEN date=? THEN 1 ELSE 2 END,
                    CASE WHEN date<? THEN 0 ELSE 1 END,date,role LIMIT 1""",(now,today,today,today)).fetchone()
                if not row:db.execute("COMMIT");return None
                token=uuid.uuid4().hex
                attempts=row["attempts"]+1
                db.execute("UPDATE jobs SET state='running',attempts=?,token=?,updated=? WHERE date=? AND role=?",(attempts,token,now,row["date"],row["role"]))
                self.event(db,row["date"],row["role"],"started",attempts)
                db.execute("COMMIT")
                return {"date":row["date"],"role":row["role"],"sha":row["sha"],"token":token,"attempts":attempts,"site":"https://www.bodgybros.com/sps"}
            except BaseException:db.execute("ROLLBACK");raise
    def finish(self,job,error=None):
        now=self.clock();attempts=job["attempts"]
        # Exception class only: never store credentials, paths or exception messages.
        code=None if error is None else re.sub(r"[^A-Za-z0-9_]","",type(error).__name__)[:60] or "Error"
        state="done" if error is None else ("failed" if attempts>=self.max_attempts else "retry")
        next_at=now+min(1800,60*2**min(attempts-1,5)) if state=="retry" else now
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                n=db.execute("UPDATE jobs SET state=?,next_at=?,token=NULL,updated=?,error_code=? WHERE date=? AND role=? AND sha=? AND token=? AND state='running'",
                    (state,next_at,now,code,job["date"],job["role"],job["sha"],job["token"])).rowcount
                if n:self.event(db,job["date"],job["role"],state,attempts,code)
                db.execute("COMMIT")
                return bool(n)
            except BaseException:db.execute("ROLLBACK");raise
    def status(self):
        with self.db() as db:
            counts={r["state"]:r["n"] for r in db.execute("SELECT state,count(*) AS n FROM jobs GROUP BY state")}
            events=[dict(r) for r in db.execute("SELECT at,date,role,event,attempts,error_code FROM events ORDER BY id DESC LIMIT 100")]
        return {"counts":{k:counts.get(k,0) for k in ("pending","running","retry","done","failed")},"events":events}

class QueueRunner:
    def __init__(self,queue,legacy_lock,index,release_connection,log=print):
        self.queue=queue;self.legacy_lock=legacy_lock;self.index=index;self.release_connection=release_connection;self.log=log
        self.guard=threading.Lock();self.wake=threading.Event();self.thread=None
    def drain(self):
        if not self.legacy_lock.acquire(blocking=False):return False
        fd=None
        try:
            fd=os.open(str(self.queue.path)+".worker.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return False
            self.queue.recover()
            for _ in range(100):
                job=self.queue.claim()
                if not job:break
                error=None
                try:self.index({k:job[k] for k in ("date","role","sha","site")})
                except Exception as exc:error=exc
                finally:
                    try:self.release_connection()
                    except Exception:pass
                if self.queue.finish(job,error):
                    self.log("[SPR QUEUE "+("DONE" if error is None else "RETRY_OR_FAILED")+"] "+job["date"]+" "+job["role"]+(" "+type(error).__name__ if error else ""),flush=True)
            return True
        finally:
            if fd is not None:os.close(fd)
            self.legacy_lock.release()
    def start(self):
        with self.guard:
            if self.thread is None or not self.thread.is_alive():
                self.thread=threading.Thread(target=self.loop,name="spr-persistent-index-queue",daemon=True)
                self.thread.start()
        self.wake.set()
    def loop(self):
        while True:
            self.wake.wait(15);self.wake.clear()
            try:self.drain()
            except Exception as exc:self.log("[SPR QUEUE WORKER ERROR] "+type(exc).__name__,flush=True)
    def submit(self,jobs):
        self.queue.enqueue(jobs)
        try:
            if jobs:self.drain()
        finally:self.start()
