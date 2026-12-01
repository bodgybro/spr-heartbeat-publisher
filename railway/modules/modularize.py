#!/usr/bin/env python3
"""One-time migration of the private, fully assembled updater into ordered modules.
No user data, credentials, or proprietary source are exported to GitHub.
Modules intentionally share the existing namespace during this migration.
The loader preserves original top-level execution order and late bindings.
"""
import ast, hashlib, json, os, pathlib, shutil, sys, tempfile, __future__
P=pathlib.Path
VERSION="railway-modules-v1"
ROOT=P("/data")/VERSION
ASSETS=("roc_domo_daily_worker_20261104.py","claim_roster_sqlite_exact_20261125.mjs")
def digest(data):return hashlib.sha256(data).hexdigest()
def read(p):return p.read_text(encoding="utf-8")
def write(p,s):p.write_text(s,encoding="utf-8")
def offsets(source):
    a=[0]
    for line in source.splitlines(keepends=True):a.append(a[-1]+len(line))
    return a
def bounds(node,off):
    start=min([node.lineno]+[d.lineno for d in getattr(node,"decorator_list",[])])
    return off[start-1],off[node.end_lineno]
def replace_nodes(source, replacements):
    off=offsets(source)
    for node,body in sorted(replacements,key=lambda x:x[0].lineno,reverse=True):
        a,b=bounds(node,off);source=source[:a]+body.rstrip()+"\n"+source[b:]
    ast.parse(source)
    return source
def migrate_functions(source,direct,rocblock):
    tree=ast.parse(source);candidate=ast.parse(direct);replacements=[]
    functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)]
    for n in candidate.body:
        if not isinstance(n,ast.FunctionDef) or n.name not in {"_spr_direct_index_runtime","_spr_direct_index_one","_spr_index_background"}:continue
        found=[f for f in functions if f.name==n.name]
        if n.name=="_spr_direct_index_one":
            found=[f for f in found if "_spr_direct_index_runtime(" in (ast.get_source_segment(source,f) or "")]
        elif n.name=="_spr_index_background":
            found=[f for f in found if "[DIRECT INDEX" in (ast.get_source_segment(source,f) or "")]
        elif n.name=="_spr_secondary_catchup":
            found=[f for f in found if "return None" in (ast.get_source_segment(source,f) or "")]
        if len(found)!=1:raise RuntimeError("Cannot uniquely resolve direct index module function "+n.name+" count="+str(len(found)))
        replacements.append((found[0],ast.get_source_segment(direct,n)))
    roc=[n for n in functions if n.name=="_roc_manual_check"]
    if len(roc)!=1:raise RuntimeError("Manual ROC function is not unique")
    old=ast.get_source_segment(source,roc[0])
    start="    with SHAREPOINT_BROWSE_LOCK:\n"
    end='    dates=", ".join(d.isoformat() for d in targets)\n'
    if old.count(start)!=1 or old.count(end)!=1:raise RuntimeError("Unexpected manual ROC lifecycle")
    a=old.index(start);b=old.index(end,a)
    # Validate only this function, not every unrelated SharePoint lock.
    if "_spr_recovery_roc_success()" not in old or old.count('_record_online_success("roc")')!=1:
        raise RuntimeError("ROC completion/recovery hooks absent")
    updated=old[:a]+rocblock+old[b:]
    if updated.count("roc_worker.process(")!=1:raise RuntimeError("ROC date processing ambiguous")
    replacements.append((roc[0],updated))
    source=replace_nodes(source,replacements)
    if "[DIRECT INDEX CANONICAL BUILDER VERIFIED]" not in source:raise RuntimeError("Canonical builder missing")
    return source
def category(node):
    if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
        n=node.name.lower()
        if "roc" in n:return "roc_reports"
        if "platform" in n or "gtfs" in n:return "platform_timetables"
        if "roster" in n or "fortnight" in n:return "rosters"
        if "index" in n or "spr_db" in n or "prewarm" in n:return "spr_indexing"
        if "dual" in n or "sftp" in n or "cpanel" in n or "upload" in n or "publish" in n:return "publishing"
        if "sharepoint" in n or "signin" in n or "auth" in n or "browser" in n:return "sharepoint"
        if "schedule" in n or "recovery" in n or "retry" in n or "update" in n or "control" in n:return "scheduler"
        if "spr" in n or "pdf" in n or "download" in n or "guard" in n:return "spr_downloads"
        if "status" in n or "heartbeat" in n or "progress" in n or "success" in n:return "status"
    return "runtime"
def split(source, dest):
    tree=ast.parse(source);off=offsets(source);blocks=[];files={};cursor=0
    # Keep the first docstring, imports, decorators, globals, and entrypoint
    # in their original order. Never import modules in a different order.
    for node in tree.body:
        _,end=bounds(node,off)
        if end<cursor:continue  # semicolon statements share one physical line
        if end==cursor:continue
        name=category(node)+".py"
        piece=source[cursor:end];cursor=end
        if blocks and blocks[-1][0]==name:blocks[-1][1]+=piece
        else:blocks.append([name,piece])
    if cursor<len(source):
        if blocks[-1][0]=="runtime.py":blocks[-1][1]+=source[cursor:]
        else:blocks.append(["runtime.py",source[cursor:]])
    if "".join(x[1] for x in blocks)!=source:raise RuntimeError("Module split not lossless")
    entries=[]
    flags=0
    for node in tree.body:
        if isinstance(node,ast.ImportFrom) and node.module=="__future__":
            for alias in node.names:flags|=getattr(__future__,alias.name).compiler_flag
    for name,body in blocks:
        # Keep named source modules readable and ordered through a manifest.
        lines=files.setdefault(name,[])
        start=len(lines)
        segment=body.splitlines(keepends=True);lines.extend(segment)
        compile(body,name,"exec",flags=flags,dont_inherit=True)
        entries.append({"module":name,"start":start,"end":len(lines)})
    dest.mkdir(parents=True,exist_ok=True)
    manifest={"version":VERSION,"flags":flags,"sequence":entries,"files":{},"source_sha256":digest(source.encode())}
    for name,lines in files.items():
        data="".join(lines).encode();(dest/name).write_bytes(data);manifest["files"][name]=digest(data)
    for name in ASSETS:
        p=P("/app")/name
        if p.is_file():
            data=p.read_bytes();(dest/name).write_bytes(data);manifest["files"][name]=digest(data)
    write(dest/"manifest.json",json.dumps(manifest,indent=2)+"\n")
    return manifest
def verify(root):
    m=json.loads(read(root/"manifest.json"))
    if m["version"]!=VERSION:raise RuntimeError("Unexpected module version")
    for name,sha in m["files"].items():
        if P(name).name!=name or digest((root/name).read_bytes())!=sha:raise RuntimeError("Module integrity failure "+name)
    files={name:read(root/name).splitlines(keepends=True) for name in m["files"] if name.endswith(".py")}
    reconstructed="".join("".join(files[e["module"]][e["start"]:e["end"]]) for e in m["sequence"])
    if digest(reconstructed.encode())!=m["source_sha256"]:raise RuntimeError("Module order or source digest mismatch")
    compile(reconstructed,"private-assembled-updater","exec")
    for e in m["sequence"]:
        compile("".join(files[e["module"]][e["start"]:e["end"]]),e["module"],"exec",flags=m["flags"],dont_inherit=True)
    return m
LOADER='''# Generated private module loader. No runtime patches.
import pathlib as _mp, json as _mj, hashlib as _mh
_mroot=_mp.Path("/data/railway-modules-v1")
_mm=_mj.loads((_mroot/"manifest.json").read_text())
_mtext={}
for _mn,_md in _mm["files"].items():
    _mb=(_mroot/_mn).read_bytes()
    if _mh.sha256(_mb).hexdigest()!=_md:raise RuntimeError("Module digest mismatch "+_mn)
    if _mn.endswith(".py"):_mtext[_mn]=_mb.decode().splitlines(keepends=True)
_mcode=[(_me["module"],_me["start"],"".join(_mtext[_me["module"]][_me["start"]:_me["end"]])) for _me in _mm["sequence"]]
if _mh.sha256("".join(_me[2] for _me in _mcode).encode()).hexdigest()!=_mm["source_sha256"]:raise RuntimeError("Module source order mismatch")
print("[RAILWAY MODULES READY] ordered private modules; no runtime patches",flush=True)
for _mf,_ml,_ms in _mcode:
    exec(compile("\\n"*_ml+_ms,str(_mroot/_mf),"exec",flags=_mm["flags"],dont_inherit=True),globals(),globals())
'''
def install(root=ROOT):
    m=verify(root)
    for name in ASSETS:
        if name not in m["files"]:raise RuntimeError("Required runtime asset missing "+name)
        shutil.copyfile(root/name,P("/app")/name)
    tmp=P("/app/spr_online_updater.module.tmp")
    write(tmp,LOADER);compile(LOADER,str(tmp),"exec")
    os.replace(tmp,P("/app/spr_online_updater.py"))
    print("[RAILWAY MODULE INSTALL VERIFIED] "+str(len(m["sequence"]))+" ordered source sections",flush=True)
def build(source_path, direct_path, roc_path, root=ROOT):
    if root.exists():raise RuntimeError("Refusing to overwrite existing private module release")
    source=migrate_functions(read(source_path),read(direct_path),read(roc_path))
    with tempfile.TemporaryDirectory(dir=root.parent,prefix=".railway-module-stage-") as tmp:
        stage=P(tmp)/"release"
        m=split(source,stage);verify(stage)
        for name in ASSETS:
            if name not in m["files"]:raise RuntimeError("Migration dependency missing "+name)
        shutil.copyfile(__file__,stage/"install.py")
        os.chmod(stage,0o700)
        os.replace(stage,root)
    install(root)
    write(root/"READY","verified private modular release\n")
if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="install":install()
    elif len(sys.argv)==5 and sys.argv[1]=="migrate":build(*(P(s) for s in sys.argv[2:]))
    else:raise SystemExit("Usage: modularize.py migrate SOURCE DIRECT ROC | install")
