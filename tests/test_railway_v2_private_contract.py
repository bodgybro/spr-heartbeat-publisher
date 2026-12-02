import pathlib,sys,unittest
P=pathlib.Path(__file__).resolve().parents[1]/"railway"/"modules"
sys.path.insert(0,str(P))
import preflight_v2 as p
import prepare_v2 as v
class PrivateContract(unittest.TestCase):
    def source(self):
        return (P/"spr_indexing.py").read_text()+"\n"+"\n".join("def "+name+"():pass" for name in p.REQUIRED)+"\n_first=_spr_direct_index_one\ndef _spr_direct_index_one(job):return _first(job)\n_second=_spr_direct_index_one\ndef _spr_direct_index_one(job):return _second(job)\n"
    def test_preserves_wrappers(self):
        source=self.source()
        self.assertTrue(p.static_contract(source,v.integrate(source))["wrapper_order_preserved"])
    def test_missing_wrapper_rejected(self):
        source=self.source().replace("def _spr_db_bodgy_remote():pass","")
        with self.assertRaises(RuntimeError):p.static_contract(source,v.integrate(source))
    def test_changed_wrapper_rejected(self):
        source=self.source()
        with self.assertRaises(RuntimeError):p.static_contract(source,v.integrate(source).replace("return _second(job)","return None"))
if __name__=="__main__":unittest.main()
