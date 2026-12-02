"""Prepare a separate verified v2 release from an installed private v1 manifest.

No source, queue content, credentials or PDF data leave the Railway volume.
This tool does not activate a release, overwrite v1, or change startup settings.
"""
import ast, hashlib, json, os, pathlib, shutil, tempfile
import modularize as legacy
from scheduler_policy import audit_source, load as load_scheduler_policy

HERE=pathlib.Path(__file__).resolve().parent
V2="railway-modules-v2"
HELPERS=("index_queue.py","mirror_reconciliation.py")
EXTRA="_spr_v2_queue_guard"
def astkey(n):return ast.dump(n,include_attributes=False)

BACKGROUND='''def _spr_v2_get_queue_runner():
    global _spr_v2_queue_runner
    with _spr_v2_queue_guard:
        if _spr_v2_queue_runner is None:
            from index_queue import IndexQueue,QueueRunner
            _spr_v2_queue_runner=QueueRunner(
                IndexQueue("/data/spr-index-queue-v2.sqlite"),
                _SPR_INDEX_RUNNING,
                lambda job:_spr_direct_index_one(job),
                lambda:_dual_release_connection())
        return _spr_v2_queue_runner

def _spr_index_background(jobs):
    runner=_spr_v2_get_queue_runner()
    runner.submit(jobs)
'''
INITIAL='''import threading as _spr_v2_threading
_spr_v2_queue_guard=_spr_v2_threading.Lock()
_spr_v2_queue_runner=None
'''
def integrate(source):
    tree=ast.parse(source)
    canonical=ast.parse((HERE/"spr_indexing.py").read_text())
    revised=ast.parse((HERE/"direct_index_v2.py").read_text())
    if EXTRA in source:raise RuntimeError("Already integrated")
    expected={n.name:astkey(n) for n in canonical.body if isinstance(n,ast.FunctionDef)}
    direct=next(n for n in revised.body if isinstance(n,ast.FunctionDef))
    # Preserve the original bounded catch-up logic, but start the durable
    # queue even when that scan finds no jobs, defers, or encounters an error.
    startup=next(n for n in canonical.body if isinstance(n,ast.FunctionDef) and n.name=="_spr_direct_startup_catchup")
    original_startup=ast.get_source_segment((HERE/"spr_indexing.py").read_text(),startup)
    lines=original_startup.splitlines()
    if lines[0]!="def _spr_direct_startup_catchup():":raise RuntimeError("Unexpected startup signature")
    startup_body=lines[0]+"\n    try:\n"+"\n".join("    "+line if line.strip() else "" for line in lines[1:])+"\n    finally:\n        _spr_v2_get_queue_runner().start()\n"
    changes=[]
    for name,body in (("_spr_direct_index_one",(HERE/"direct_index_v2.py").read_text()),("_spr_index_background",INITIAL+"\n"+BACKGROUND),("_spr_direct_startup_catchup",startup_body)):
        found=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name and astkey(n)==expected[name]]
        if len(found)!=1:raise RuntimeError("V1 canonical preimage not unique: "+name)
        changes.append((found[0],body))
    result=legacy.replace_nodes(source,changes)
    compile(result,"private-v2","exec")
    return result

def reconstruct(root,manifest):
    files={name:(root/name).read_text().splitlines(keepends=True) for name in manifest["files"] if name.endswith(".py")}
    return "".join("".join(files[e["module"]][e["start"]:e["end"]]) for e in manifest["sequence"])

def prepare(v1,destination):
    v1=pathlib.Path(v1);destination=pathlib.Path(destination)
    if destination.exists():raise RuntimeError("Refusing to overwrite any existing release")
    if not (v1/"READY").is_file():raise RuntimeError("V1 readiness marker absent")
    manifest=legacy.verify(v1)
    original=reconstruct(v1,manifest)
    policy=load_scheduler_policy()
    scheduler_audit=audit_source(original,policy)
    source=integrate(original)
    if audit_source(source,policy)!=scheduler_audit:raise RuntimeError('Candidate scheduler policy drift')
    with tempfile.TemporaryDirectory(dir=destination.parent,prefix=".v2-stage-") as tmp:
        stage=pathlib.Path(tmp)/"release"
        old_version,old_assets=legacy.VERSION,legacy.ASSETS
        try:
            legacy.VERSION=V2;legacy.ASSETS=()
            m=legacy.split(source,stage)
            for name in old_assets:
                if name not in manifest["files"]:raise RuntimeError("V1 asset missing")
                shutil.copyfile(v1/name,stage/name)
                m["files"][name]=legacy.digest((stage/name).read_bytes())
            for name in (*HELPERS,"install_v2.py","modularize.py","queue_status.py","scheduler_policy.py","scheduler-policy.json"):
                shutil.copyfile(HERE/name,stage/name)
                m["files"][name]=legacy.digest((stage/name).read_bytes())
            (stage/"scheduler-audit.json").write_text(json.dumps(scheduler_audit,indent=2)+"\n")
            m["files"]["scheduler-audit.json"]=legacy.digest((stage/"scheduler-audit.json").read_bytes())
            (stage/"manifest.json").write_text(json.dumps(m,indent=2)+"\n")
            legacy.verify(stage)
        finally:
            legacy.VERSION=old_version;legacy.ASSETS=old_assets
        # Preparation deliberately does not install /app or set a live marker.
        (stage/"PREPARED").write_text("Verified candidate; activation not performed\n")
        os.chmod(stage,0o700)
        os.rename(stage,destination)
    print("[RAILWAY V2 PREPARED] exact v1 source and verified candidate; not activated",flush=True)

if __name__=="__main__":
    import sys
    if len(sys.argv)!=3:raise SystemExit("Usage: prepare_v2.py V1_DIRECTORY NEW_CANDIDATE_DIRECTORY")
    prepare(sys.argv[1],sys.argv[2])
