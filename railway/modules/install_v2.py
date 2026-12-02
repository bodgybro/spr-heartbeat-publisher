"""Install a verified, explicitly selected private v2 release into /app.

Preparing a release never installs it. The v1 directory is not modified.
"""
import json, os, pathlib, shutil, sys, tempfile
import modularize as legacy

HELPERS=("index_queue.py","mirror_reconciliation.py")
VERSION="railway-modules-v2"
LOADER='''# Verified private v2 module loader. No historical patches.
import pathlib as _mp, json as _mj, hashlib as _mh, sys as _my, types as _mt
_mroot=_mp.Path(__RELEASE_ROOT__)
_mm=_mj.loads((_mroot/"manifest.json").read_text())
if _mm["version"]!="railway-modules-v2":raise RuntimeError("Unexpected private release")
_mbytes={}
for _mn,_md in _mm["files"].items():
    if _mp.Path(_mn).name!=_mn:raise RuntimeError("Invalid module name")
    _mb=(_mroot/_mn).read_bytes()
    if _mh.sha256(_mb).hexdigest()!=_md:raise RuntimeError("Module digest mismatch "+_mn)
    _mbytes[_mn]=_mb
_mtext={_mn:_mb.decode("utf-8").splitlines(keepends=True) for _mn,_mb in _mbytes.items() if _mn.endswith(".py")}
_mcode=[(_me["module"],_me["start"],"".join(_mtext[_me["module"]][_me["start"]:_me["end"]])) for _me in _mm["sequence"]]
if _mh.sha256("".join(_me[2] for _me in _mcode).encode()).hexdigest()!=_mm["source_sha256"]:raise RuntimeError("Module source order mismatch")
for _mhelper in ("index_queue","mirror_reconciliation"):
    if _mhelper in _my.modules:raise RuntimeError("Unexpected preloaded helper "+_mhelper)
    _mmod=_mt.ModuleType(_mhelper)
    _mmod.__file__=str(_mroot/(_mhelper+".py"))
    _my.modules[_mhelper]=_mmod
    exec(compile(_mbytes[_mhelper+".py"],_mmod.__file__,"exec",dont_inherit=True),_mmod.__dict__)
print("[RAILWAY V2 MODULES READY] integrity verified; independent index services",flush=True)
for _mf,_ml,_ms in _mcode:
    exec(compile("\\n"*_ml+_ms,str(_mroot/_mf),"exec",flags=_mm["flags"],dont_inherit=True),globals(),globals())
'''

def verified_manifest(root):
    root=pathlib.Path(root)
    if not root.is_absolute() or root.is_symlink():raise RuntimeError("Invalid release directory")
    if not (root/"PREPARED").is_file():raise RuntimeError("V2 preparation marker absent")
    previous=legacy.VERSION
    try:
        legacy.VERSION=VERSION
        manifest=legacy.verify(root)
    finally:legacy.VERSION=previous
    for name in (*legacy.ASSETS,*HELPERS,"install_v2.py","modularize.py","scheduler_policy.py","scheduler-policy.json","scheduler-audit.json"):
        if name not in manifest["files"] or (root/name).is_symlink():raise RuntimeError("Missing or invalid dependency "+name)
    # The offline preparation report proves literal compatibility only.
    from scheduler_policy import audit_source,load
    files={name:(root/name).read_text().splitlines(keepends=True) for name in manifest["files"] if name.endswith(".py")}
    source="".join("".join(files[e["module"]][e["start"]:e["end"]]) for e in manifest["sequence"])
    expected=audit_source(source,load(root/"scheduler-policy.json"))
    if expected!=json.loads((root/"scheduler-audit.json").read_text()):raise RuntimeError("Scheduler compatibility record mismatch")
    return manifest

def install(root,app=pathlib.Path("/app")):
    root=pathlib.Path(root);app=pathlib.Path(app)
    manifest=verified_manifest(root)
    if not app.is_absolute() or not app.is_dir() or app.is_symlink():raise RuntimeError("Invalid application directory")
    loader=LOADER.replace("__RELEASE_ROOT__",repr(str(root)))
    compile(loader,"private-v2-loader","exec")
    with tempfile.TemporaryDirectory(dir=app,prefix=".v2-install-") as tmp:
        stage=pathlib.Path(tmp)
        for name in legacy.ASSETS:
            shutil.copyfile(root/name,stage/name)
            if legacy.digest((stage/name).read_bytes())!=manifest["files"][name]:raise RuntimeError("Staged dependency changed")
        (stage/"spr_online_updater.py").write_text(loader,encoding="utf-8")
        # Publish the loader last: no new caller can run before assets exist.
        for name in (*legacy.ASSETS,"spr_online_updater.py"):
            os.replace(stage/name,app/name)
    print("[RAILWAY V2 INSTALL VERIFIED] "+str(len(manifest["sequence"]))+" ordered sections",flush=True)

if __name__=="__main__":
    if sys.argv[1:]!=["install"]:raise SystemExit("Usage: install_v2.py install")
    install(pathlib.Path(__file__).resolve().parent)
