import ast,pathlib,sys,tempfile,unittest
P=pathlib.Path(__file__).resolve().parents[1]/"railway"/"modules"
sys.path.insert(0,str(P))
import prepare_v2 as v
import modularize as m
class IntegrationTests(unittest.TestCase):
    def test_canonical_only(self):
        source=(P/"spr_indexing.py").read_text()
        out=v.integrate(source)
        self.assertIn("ensure_mirror_original",out)
        self.assertIn("runner.submit(jobs)",out)
        self.assertIn("lambda job:_spr_direct_index_one(job)",out)
        compile(out,"candidate","exec")
        with self.assertRaises(RuntimeError):v.integrate(source.replace("Upload indexer active","changed").replace("Worker already active","changed"))
        with self.assertRaises(RuntimeError):v.integrate(source+"\n"+source)
    def test_busy_startup_resumes_existing_queue(self):
        from unittest.mock import Mock,patch
        source=(P/"spr_indexing.py").read_text()
        tree=ast.parse(v.integrate(source))
        startup=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_spr_direct_startup_catchup")
        runner=Mock()
        lock=Mock();lock.acquire.return_value=False
        ns={"_SPR_INDEX_RUNNING":lock,"_spr_v2_get_queue_runner":lambda:runner}
        exec(compile(ast.Module(body=[startup],type_ignores=[]),"fixture","exec"),ns)
        with patch("time.sleep"):
            ns["_spr_direct_startup_catchup"]()
        runner.start.assert_called_once_with()
        lock.release.assert_not_called()
    def test_startup_failure_resumes_existing_queue(self):
        from unittest.mock import Mock,patch
        tree=ast.parse(v.integrate((P/"spr_indexing.py").read_text()))
        startup=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_spr_direct_startup_catchup")
        runner=Mock();lock=Mock();lock.acquire.return_value=True
        ns={"_SPR_INDEX_RUNNING":lock,"_spr_v2_get_queue_runner":lambda:runner,"_spr_direct_primary_sftp":Mock(side_effect=RuntimeError("fixture"))}
        exec(compile(ast.Module(body=[startup],type_ignores=[]),"fixture","exec"),ns)
        with patch("time.sleep"):
            ns["_spr_direct_startup_catchup"]()
        runner.start.assert_called_once_with()
        lock.release.assert_called_once_with()
    def test_prepares_without_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);old=root/"v1";new=root/"v2"
            source=(P/"spr_indexing.py").read_text()+"\nAUTO_RUN_TIMES = [(8,0),(12,0),(16,0),(22,0)]\ndef auto_update_scheduler():\n    for h,m in AUTO_RUN_TIMES:\n        start_background_update(site, roc_noon=(h==12 and m==0))\ndef publish_updater_status():\n    return {\"auto\":[\"08:00\",\"12:00\",\"16:00\",\"22:00\"]}\n"
            assets=m.ASSETS
            try:
                m.ASSETS=()
                m.split(source,old)
                (old/"READY").write_text("synthetic")
                v.prepare(old,new)
            finally:m.ASSETS=assets
            self.assertTrue((new/"PREPARED").is_file())
            self.assertFalse((new/"READY").exists())
            self.assertTrue((new/"scheduler-audit.json").is_file())
            self.assertTrue((old/"READY").is_file())
            self.assertEqual(m.VERSION,"railway-modules-v1")
            with self.assertRaises(RuntimeError):v.prepare(old,new)
            bad=root/"bad-v1";m.split(source.replace("h==12 and m==0","h==8 and m==0"),bad);(bad/"READY").write_text("synthetic")
            with self.assertRaises(ValueError):v.prepare(bad,root/"blocked")
            self.assertFalse((root/"blocked").exists())
if __name__=="__main__":unittest.main()
