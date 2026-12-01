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
    def test_prepares_without_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);old=root/"v1";new=root/"v2"
            source=(P/"spr_indexing.py").read_text()
            assets=m.ASSETS
            try:
                m.ASSETS=()
                m.split(source,old)
                (old/"READY").write_text("synthetic")
                v.prepare(old,new)
            finally:m.ASSETS=assets
            self.assertTrue((new/"PREPARED").is_file())
            self.assertFalse((new/"READY").exists())
            self.assertTrue((old/"READY").is_file())
            self.assertEqual(m.VERSION,"railway-modules-v1")
            with self.assertRaises(RuntimeError):v.prepare(old,new)
if __name__=="__main__":unittest.main()
