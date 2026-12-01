import hashlib,io,pathlib,stat,tempfile,threading,unittest,sys
from types import SimpleNamespace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"railway"/"modules"))
from index_queue import IndexQueue,QueueRunner
from mirror_reconciliation import ensure_mirror_original
class FakeFTP:
    def __init__(self):self.files={};self.race=None
    def lstat(self,p):
        if p not in self.files:raise FileNotFoundError(p)
        return SimpleNamespace(st_mode=stat.S_IFREG|0o644)
    def open(self,p,mode):
        if p in self.files:raise FileExistsError(p)
        owner=self
        class Out(io.BytesIO):
            def __exit__(self,*exc):owner.files[p]=self.getvalue();self.close()
        return Out()
    def chmod(self,p,mode):pass
    def rename(self,a,b):
        if self.race is not None:self.files[b]=self.race;self.race=None
        if b in self.files:raise FileExistsError(b)
        self.files[b]=self.files.pop(a)
    def remove(self,p):
        if p not in self.files:raise FileNotFoundError(p)
        del self.files[p]
class QueueTests(unittest.TestCase):
    def test_persistence_and_retry(self):
        with tempfile.TemporaryDirectory() as d:
            t=[1796126400];clock=lambda:t[0];p=pathlib.Path(d)/"queue.sqlite"
            q=IndexQueue(p,clock,max_attempts=2)
            a={"date":"2026-12-02","role":"driver","sha":"a"*64}
            q.enqueue([a,a]);self.assertEqual(q.status()["counts"]["pending"],1)
            first=q.claim();q.finish(first,RuntimeError("do not persist this"))
            self.assertIsNone(q.claim());t[0]+=61
            q=IndexQueue(p,clock,max_attempts=2)
            second=q.claim();self.assertEqual(second["attempts"],2)
            q.finish(second,RuntimeError("secret"));self.assertEqual(q.status()["counts"]["failed"],1)
            self.assertNotIn("secret",str(q.status()))
            q.enqueue([a]);running=q.claim()
            q.enqueue([{**a,"sha":"b"*64}])
            self.assertFalse(q.finish(running))
            new=q.claim();self.assertEqual(new["sha"],"b"*64)
            q.recover();self.assertEqual(q.status()["counts"]["retry"],1)
    def test_deferred_work_not_lost(self):
        with tempfile.TemporaryDirectory() as d:
            q=IndexQueue(pathlib.Path(d)/"queue.sqlite")
            lock=threading.Lock();lock.acquire();seen=[]
            runner=QueueRunner(q,lock,lambda job:seen.append(job["date"]),lambda:None,log=lambda *a,**k:None)
            q.enqueue([{"date":"2026-12-02","role":"guard","sha":"a"*64}])
            self.assertFalse(runner.drain());self.assertEqual(q.status()["counts"]["pending"],1)
            lock.release();self.assertTrue(runner.drain());self.assertEqual(seen,["2026-12-02"])
    def test_mirror(self):
        data=b"%PDF"+b"x"*1200;sha=hashlib.sha256(data).hexdigest()
        ftp=FakeFTP();target="/mirror/spr/d/All Drivers Combined.pdf"
        run=lambda:ensure_mirror_original(ftp=ftp,target=target,sha=sha,read_primary=lambda:data,remote_sha=lambda p:hashlib.sha256(ftp.files[p]).hexdigest())
        self.assertEqual(run(),"restored");self.assertEqual(run(),"current")
        ftp.files[target]=b"different"
        with self.assertRaises(RuntimeError):run()
        self.assertEqual(ftp.files[target],b"different")
        del ftp.files[target];ftp.race=b"concurrent different source"
        with self.assertRaises(RuntimeError):run()
        self.assertEqual(ftp.files[target],b"concurrent different source")
        self.assertEqual(len(ftp.files),1)
if __name__=="__main__":unittest.main()
