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
