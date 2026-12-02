def _spr_direct_index_one(job):
    import hashlib,json,os,pathlib,re,subprocess,tempfile
    date=str(job.get("date",""))
    role=str(job.get("role",""))
    sha=str(job.get("sha",""))
    if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}",date) or role not in ("driver","guard") or not re.fullmatch(r"[a-f0-9]{64}",sha):
        raise RuntimeError("Untrusted queued SPR index parameters")
    from datetime import date as Date
    if Date.fromisoformat(date).isoformat()!=date:raise RuntimeError("Invalid date")
    folder="d" if role=="driver" else "g"
    label="Drivers" if role=="driver" else "Guards"
    filename="All "+label+" Combined "+date[8:10]+"_"+date[5:7]+"_"+date[:4]+".pdf"
    print("  [DIRECT INDEX JOB] "+date+" "+role+" checking published hashes",flush=True)
    ssh,ftp,root=_spr_direct_primary_sftp()
    print("  [DIRECT INDEX STAGE] "+date+" "+role+" primary_connected",flush=True)
    try:
        pdfdir=_spr_remote_subdir(root,"drivers" if role=="driver" else "guards")
        original_path=pdfdir+"/"+filename
        # Skip already verified dual-site indexes BEFORE downloading large PDFs.
        # Queued SHA comes from the original upload or remote source SHA check.
        # The live proprietary parser remains in its private account directory.
        private=os.environ["CPANEL_HOME"].rstrip("/")+"/sps-private-assets/rc230-proprietary-runtime.min.js"
        engine=_spr_direct_read(ftp,private,max_bytes=6_000_000)
        print("  [DIRECT INDEX STAGE] "+date+" "+role+" engine_read bytes="+str(len(engine)),flush=True)
        # The active engine is trusted from the primary private path, but
        # literal byte substring checks wrongly reject valid JS formatting.
        # Validate exact declared versions and every required vector parser
        # function; the Node builder also verifies AST and real-PDF output.
        parser_text=engine.decode("utf-8")
        mismatches=[]
        detected_retain=None
        for name,want in (("SPR_PARSER_BUILD",666),
                          ("SPR_PAGE_LAYOUT_BUILD",595),
                          ("SPR_RETAIN_VERSION",None)):
            found=re.search(r"\b(?:const|let|var)\s+"+re.escape(name)+
                            r"\s*=\s*(\d+)\b",parser_text)
            version=int(found.group(1)) if found else None
            if name=="SPR_RETAIN_VERSION":
                detected_retain=version
                if version is None or not (1<=version<=32):
                    mismatches.append(name+"="+str(version))
            elif version!=want:
                mismatches.append(name+"="+str(version))
        for name in ("rc242DrawnVerticalDividers",
                     "rc242DocumentDividerTemplate",
                     "rc242VerifiedPageDividers",
                     "reconstructSprLines","sprPagesMatchRole",
                     "interpretDocument","buildShiftSummaries",
                     "prepareShiftRuntimeIndexes",
                     "sprEncodeRetainedIndex","sprDecodeRetainedIndex",
                     "rc175OutgoingPlace"):
            if not re.search(r"\bfunction\s+"+re.escape(name)+r"\s*\(",parser_text):
                mismatches.append(name)
        if mismatches:
            raise RuntimeError("Active private SPR parser incompatible: "+
                               ",".join(mismatches[:8]))
        print("  [DIRECT INDEX PARSER VERIFIED] build=666 layout=595 retain="+
              str(detected_retain)+" vector_dividers=1",flush=True)
        engine_sha=hashlib.sha256(engine).hexdigest()
        remote_index=pdfdir.rsplit("/",1)[0]+"/i/"+folder
        # Ensure exact current indexes get skipped before expensive Node work.
        def primary_current():
            try:
                meta=_spr_direct_read(ftp,remote_index+"/"+date+".meta.json",max_bytes=100000)
                data=_spr_direct_read(ftp,remote_index+"/"+date+".json.gz",max_bytes=18_000_000)
                return _spr_direct_meta_good(meta,data,role,date,sha,engine_sha)
            except FileNotFoundError:return False
        primary=primary_current()
        print("  [DIRECT INDEX STAGE] "+date+" "+role+" primary_current="+str(primary),flush=True)
        secondary=False
        if _dual_enabled():
            print("  [DIRECT INDEX STAGE] "+date+" "+role+" kustom_connecting",flush=True)
            kssh,kftp=_dual_connection()
            print("  [DIRECT INDEX STAGE] "+date+" "+role+" kustom_connected",flush=True)
            kpdf=_dual_rel("spr/"+folder+"/"+filename)
            from mirror_reconciliation import ensure_mirror_original
            mirror_result=ensure_mirror_original(
                ftp=kftp,target=kpdf,sha=sha,
                read_primary=lambda:_spr_direct_read(ftp,original_path),
                remote_sha=lambda path:_dual_remote_sha(kssh,kftp,path))
            print("  [DIRECT INDEX MIRROR] "+date+" "+role+" "+mirror_result,flush=True)
            try:
                kmeta=_spr_direct_read(kftp,_dual_rel("spr/i/"+folder+"/"+date+".meta.json"),100000)
                kindex=_spr_direct_read(kftp,_dual_rel("spr/i/"+folder+"/"+date+".json.gz"),18_000_000)
                secondary=_spr_direct_meta_good(kmeta,kindex,role,date,sha,engine_sha)
            except FileNotFoundError:secondary=False
        print("  [DIRECT INDEX STAGE] "+date+" "+role+" secondary_current="+str(secondary),flush=True)
        # One-time explicit rebuild to prove 23 Nov uses strict vector dividers.
        # The marker is persisted only after both sites receive verified output.
        force_marker=pathlib.Path("/data/.spr-vector-23nov-reindex-"+role+"-v1")
        force_rebuild=(date=="2026-11-23" and not force_marker.exists())
        if force_rebuild:
            print("  [DIRECT INDEX FORCED VECTOR REBUILD] "+date+" "+role+" ignoring current index hashes",flush=True)
            primary=False
            secondary=False
        if primary and (secondary or not _dual_enabled()):
            print("  [DIRECT INDEX CURRENT] "+date+" "+role+" both sites source verified",flush=True)
            return
        original=_spr_direct_read(ftp,original_path)
        if not original.startswith(b"%PDF") or hashlib.sha256(original).hexdigest()!=sha:
            raise RuntimeError("Original Bodgybros PDF has changed since upload")
        print("  [DIRECT INDEX BUILD] "+date+" "+role+" verified original source",flush=True)
        node,builder,home,env,indexer_sha=_spr_direct_index_runtime()
        with tempfile.TemporaryDirectory(prefix="spr-index-",dir=str(home)) as tmp:
            work=pathlib.Path(tmp)
            pdf=work/filename;pdf.write_bytes(original)
            parser=work/"active-parser.js";parser.write_bytes(engine)
            out=work/"output";out.mkdir()
            command=[node,"--max-old-space-size=4096",str(builder),str(parser),
                     str(pdf),date,role,str(out)]
            result=subprocess.run(command,cwd=home,env=env,text=True,
                         capture_output=True,timeout=360)
            if result.returncode:
                raise RuntimeError("Node PDF indexer failed "+str(result.returncode)+
                                   ": "+next((line.strip() for line in result.stderr.splitlines() if line.startswith(("Error:","TypeError:","ReferenceError:","SyntaxError:"))),"No structured Node error")[:180])
            gz=out/(date+".json.gz")
            meta=out/(date+".meta.json")
            if not gz.is_file() or not meta.is_file():
                raise RuntimeError("Exact Node index outputs missing")
            info=json.loads(meta.read_text())
            info["indexerEngineSha256"]=engine_sha
            meta.write_text(json.dumps(info,separators=(",",":")))
            compressed,sidecar,records,shifts=_spr_direct_verify_built(
                gz,meta,role,date,sha,engine_sha)
            if not primary:_spr_direct_primary_publish(ftp,remote_index,date,compressed,sidecar)
            if _dual_enabled() and not secondary:
                _dual_store("spr/i/"+folder+"/"+date+".json.gz",compressed)
                _dual_store("spr/i/"+folder+"/"+date+".meta.json",sidecar)
            if force_rebuild and (not _dual_enabled() or kftp is not None):
                force_marker.write_text("verified vector-only rebuild on both sites\\n")
            print("  [DIRECT INDEX VERIFIED] "+date+" "+role+
                  " records="+str(records)+" shifts="+str(shifts)+
                  " primary="+str(not primary)+" mirror="+str(_dual_enabled() and not secondary),
                  flush=True)
    finally:
        try:ftp.close()
        except Exception:pass
        ssh.close()
