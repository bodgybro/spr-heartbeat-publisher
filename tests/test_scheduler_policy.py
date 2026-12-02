import ast,copy,json,pathlib,sys,tempfile,unittest
from datetime import datetime,timezone
P=pathlib.Path(__file__).resolve().parents[1]/'railway'/'modules'
sys.path.insert(0,str(P))
import scheduler_policy as s
import modularize as m
SOURCE='''AUTO_RUN_TIMES = [(8,0),(12,0),(16,0),(22,0)]
def auto_update_scheduler():
    for h,m in AUTO_RUN_TIMES:
        start_background_update(site, roc_noon=(h==12 and m==0))
def publish_updater_status():
    return {"auto":["08:00","12:00","16:00","22:00"]}
'''
class SchedulerPolicyTests(unittest.TestCase):
    def test_reference(self):
        d=s.load()
        self.assertEqual(s.slots(d),[(8,0),(12,0),(16,0),(22,0)])
        self.assertEqual(d['roc_scheduled_time'],'12:00')
        self.assertEqual(d['platform_refresh']['owner'],'website-platform-cron')
    def test_dst_and_noon(self):
        d=s.load()
        self.assertEqual(s.slot_key(d,datetime(2026,12,2,1,tzinfo=timezone.utc)),{'slot':'2026-12-02 12:00','roc':True})
        self.assertEqual(s.slot_key(d,datetime(2027,6,2,2,tzinfo=timezone.utc)),{'slot':'2027-06-02 12:00','roc':True})
        self.assertEqual(s.slot_key(d,datetime(2026,12,1,21,tzinfo=timezone.utc)),{'slot':'2026-12-02 08:00','roc':False})
        self.assertIsNone(s.slot_key(d,datetime(2026,12,2,1,1,tzinfo=timezone.utc)))
        with self.assertRaises(ValueError):s.slot_key(d,datetime(2026,12,2,12))
    def test_invalid_policy(self):
        for key,value in [('spr_roster_times',['12:00','08:00']),('spr_roster_times',['08:00','08:00','12:00']),('roc_scheduled_time','13:00'),('timezone','UTC'),('schema',True)]:
            d=s.load();d[key]=value
            with tempfile.TemporaryDirectory() as tmp:
                p=pathlib.Path(tmp)/'policy.json';p.write_text(json.dumps(d))
                with self.assertRaises(ValueError):s.load(p)
    def test_private_audit_drift(self):
        d=s.load()
        self.assertTrue(s.audit_source(SOURCE,d)['private_schedule_literals_match'])
        self.assertFalse(s.audit_source(SOURCE,d)['runtime_execution_verified'])
        for text in [SOURCE+SOURCE,SOURCE.replace('(8,0)','(9,0)'),SOURCE.replace('h==12','h==8'),SOURCE.replace('"08:00"','"09:00"'),SOURCE.replace('in AUTO_RUN_TIMES','in []'),SOURCE.replace('[(8,0),(12,0),(16,0),(22,0)]','get_slots()')]:
            with self.assertRaises(ValueError):s.audit_source(text,d)
    def test_private_release_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)/'v1';m.split(SOURCE,root);(root/'READY').write_text('synthetic')
            before={p.name:p.read_bytes() for p in root.iterdir()}
            self.assertTrue(s.audit_private(root)['private_schedule_literals_match'])
            self.assertEqual(before,{p.name:p.read_bytes() for p in root.iterdir()})
            (root/'scheduler.py').write_text('changed')
            with self.assertRaises(RuntimeError):s.audit_private(root)
if __name__=='__main__':unittest.main()
