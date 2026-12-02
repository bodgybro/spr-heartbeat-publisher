import pathlib,sys,tempfile,unittest,subprocess
P=pathlib.Path(__file__).resolve().parents[1]/"railway"/"modules"
sys.path.insert(0,str(P))
import prepare_v2 as v
import modularize as m
import install_v2 as i
from index_queue import IndexQueue
from queue_status import read_status
class ReleaseTests(unittest.TestCase):
    def test_install_verified_candidate_in_isolated_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);old=root/"v1";new=root/"v2";app=root/"app";app.mkdir()
            assets=m.ASSETS
            try:
                m.ASSETS=()
                source=(P/"spr_indexing.py").read_text()+"\nAUTO_RUN_TIMES = [(8,0),(12,0),(16,0),(22,0)]\ndef auto_update_scheduler():\n    for h,m in AUTO_RUN_TIMES:\n        start_background_update(site, roc_noon=(h==12 and m==0))\ndef publish_updater_status():\n    return {\"auto\":[\"08:00\",\"12:00\",\"16:00\",\"22:00\"]}\n"+"\nprint('SYNTHETIC_V2_RUNTIME_OK',flush=True)\n"
                m.split(source,old);(old/"READY").write_text("synthetic")
                v.prepare(old,new)
                i.install(new,app)
                loaded=subprocess.check_output([sys.executable,str(app/"spr_online_updater.py")],text=True)
                self.assertIn("RAILWAY V2 MODULES READY",loaded)
                self.assertIn("SYNTHETIC_V2_RUNTIME_OK",loaded)
                before=(app/"spr_online_updater.py").read_bytes()
                (new/"index_queue.py").write_text("tampered")
                with self.assertRaises(RuntimeError):i.install(new,app)
                self.assertEqual(before,(app/"spr_online_updater.py").read_bytes())
                self.assertTrue((old/"READY").is_file())
            finally:m.ASSETS=assets
    def test_status_does_not_create_missing_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"queue.sqlite"
            self.assertEqual(read_status(path),{"available":False})
            self.assertFalse(path.exists())
            q=IndexQueue(path);q.enqueue([{"date":"2026-12-02","role":"driver","sha":"a"*64}])
            q.finish(q.claim(),RuntimeError("private credential fixture"))
            before=path.read_bytes()
            result=read_status(path)
            self.assertEqual(result["counts"]["retry"],1)
            self.assertNotIn("private credential fixture",str(result))
            self.assertNotIn("a"*64,str(result))
            self.assertEqual(path.read_bytes(),before)
if __name__=="__main__":unittest.main()
