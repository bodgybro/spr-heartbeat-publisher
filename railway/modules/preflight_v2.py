"""Non-activating private compatibility check. No scheduler or uploader is executed."""
import ast, hashlib, json, pathlib, sys, tempfile
import modularize as legacy
import prepare_v2 as candidate

REQUIRED=(" _spr_db_bodgy_remote _spr_db_bodgy_scheduled_retry "
          "_spr_db_kustom_remote _spr_db_kustom_scheduled_retry "
          "_cc_roster_index_after_archive _roster_history_archive_verified "
          "_spr_direct_primary_sftp _dual_connection _dual_release_connection "
          "_roc_manual_check").split()

def named_functions(source):
    return [n.name for n in ast.parse(source).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]

def static_contract(source,updated):
    old=ast.parse(source);new=ast.parse(updated)
    def count(tree,name):
        return sum(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name for n in tree.body)
    absent=[name for name in REQUIRED if not count(old,name)]
    if absent:raise RuntimeError("Missing existing runtime integration")
    # Compare ALL unaffected top-level AST nodes, preserving alias assignments,
    # thread setup and the existing later redefinitions of the index wrapper.
    canonical=ast.parse((candidate.HERE/"spr_indexing.py").read_text())
    replace_names={"_spr_direct_index_one","_spr_index_background","_spr_direct_startup_catchup"}
    selected={ast.dump(n,include_attributes=False) for n in canonical.body if isinstance(n,ast.FunctionDef) and n.name in replace_names}
    old_nodes=[ast.dump(n,include_attributes=False) for n in old.body if ast.dump(n,include_attributes=False) not in selected]
    new_nodes=[ast.dump(n,include_attributes=False) for n in new.body]
    pos=0
    for item in new_nodes:
        if pos<len(old_nodes) and item==old_nodes[pos]:pos+=1
    if pos!=len(old_nodes):raise RuntimeError("Existing integration order changed")
    if any(count(old,n)!=count(new,n) for n in REQUIRED):raise RuntimeError("Integration function count changed")
    if count(old,"_spr_direct_index_one")<3 or count(new,"_spr_direct_index_one")!=count(old,"_spr_direct_index_one"):
        raise RuntimeError("Expected primary and two later database wrappers")
    return {"wrapper_order_preserved":True,"required_integrations":len(REQUIRED),"index_function_definitions":count(new,"_spr_direct_index_one")}

def verify_private(v1,scratch):
    v1=pathlib.Path(v1);scratch=pathlib.Path(scratch)
    if not (v1/"READY").is_file():raise RuntimeError("V1 readiness missing")
    manifest=legacy.verify(v1)
    if any(name not in manifest["files"] for name in legacy.ASSETS):raise RuntimeError("Private asset missing")
    before=hashlib.sha256((v1/"manifest.json").read_bytes()).hexdigest()
    source=candidate.reconstruct(v1,manifest)
    updated=candidate.integrate(source)
    proof=static_contract(source,updated)
    with tempfile.TemporaryDirectory(dir=scratch,prefix="v2-private-proof-") as tmp:
        release=pathlib.Path(tmp)/"candidate"
        candidate.prepare(v1,release)
        assert (release/"PREPARED").is_file() and not (release/"READY").exists()
    if hashlib.sha256((v1/"manifest.json").read_bytes()).hexdigest()!=before:raise RuntimeError("V1 changed while checking")
    legacy.verify(v1)
    return {**proof,"private_manifest_verified":True,"candidate_prepared_in_scratch":True,"v1_unchanged":True,"activation_performed":False}

if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("Usage: preflight_v2.py V1_DIRECTORY EXISTING_SCRATCH_DIRECTORY")
    try:print("RAILWAY_V2_PRIVATE_PREFLIGHT "+json.dumps(verify_private(sys.argv[1],sys.argv[2]),sort_keys=True))
    except Exception as exc:
        print("RAILWAY_V2_PRIVATE_PREFLIGHT_FAILED "+type(exc).__name__)
        raise SystemExit(1)
