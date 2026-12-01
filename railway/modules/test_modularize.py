import importlib.util,tempfile,pathlib,sys,ast
p=pathlib.Path(__file__).with_name("modularize.py")
s=importlib.util.spec_from_file_location("migration",p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
source='''# original
from __future__ import annotations
events=[]
def download_spr(): events.append("spr")
def _roc_manual_check(): events.append("roc")
alias=download_spr
def download_spr(): events.append("new")
def _spr_index_background(): alias()
_spr_index_background()
_roc_manual_check()
download_spr()
'''
with tempfile.TemporaryDirectory() as t:
 p=pathlib.Path(t);manifest=m.split(source,p);m.verify(p)
 expected={};exec(source,expected,expected)
 actual={}
 for e in manifest["sequence"]:
  body="".join((p/e["module"]).read_text().splitlines(keepends=True)[e["start"]:e["end"]])
  exec(compile(body,e["module"],"exec",flags=manifest["flags"],dont_inherit=True),actual,actual)
 assert actual["events"]==expected["events"]==["spr","roc","new"]
 (p/"spr_downloads.py").write_text("tampered")
 try:m.verify(p)
 except RuntimeError:pass
 else:raise AssertionError("tampered source accepted")
print("RAILWAY_MODULE_ORDER_AND_INTEGRITY_TEST_PASS")

direct="""def _spr_direct_index_runtime():
    return '[DIRECT INDEX CANONICAL BUILDER VERIFIED]'
def _spr_direct_index_one(job):
    return _spr_direct_index_runtime()
def _spr_index_background(jobs):
    return '[DIRECT INDEX FIXED]'
"""
original="""def _spr_direct_index_runtime():
    return 'old'
def _spr_direct_index_one(job):
    return _spr_direct_index_runtime()
def _spr_index_background(jobs):
    return '[DIRECT INDEX OLD]'
def other_sharepoint_job():
    with SHAREPOINT_BROWSE_LOCK:
        pass
def _roc_manual_check():
    with SHAREPOINT_BROWSE_LOCK:
        pass
    dates=", ".join(d.isoformat() for d in targets)
    _record_online_success("roc")
    _spr_recovery_roc_success()
saved=_spr_direct_index_one
def _spr_direct_index_one(job):
    return saved(job)
"""
roc='    with SHAREPOINT_BROWSE_LOCK:\n        for report_date in targets:\n            roc_worker.process(None)\n'
fixed=m.migrate_functions(original,direct,roc)
assert fixed.count('with SHAREPOINT_BROWSE_LOCK:')==2
assert 'saved=_spr_direct_index_one' in fixed
assert fixed.count('def _spr_direct_index_one(')==2
assert 'CANONICAL BUILDER VERIFIED' in fixed
assert 'for report_date in targets:' in fixed
print("RAILWAY_ROC_LOCK_SCOPE_AND_INDEX_WRAPPER_TEST_PASS")
