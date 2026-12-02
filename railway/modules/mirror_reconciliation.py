"""Missing-mirror repair. Never overwrite a different existing original PDF."""
import hashlib, pathlib, re, stat, uuid
def ensure_mirror_original(*,ftp,target,sha,read_primary,remote_sha):
    if not re.fullmatch(r"[a-f0-9]{64}",sha) or not pathlib.PurePosixPath(target).is_absolute():
        raise ValueError("Invalid mirror proof")
    def existing():
        try:info=ftp.lstat(target)
        except FileNotFoundError:return False
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError("Mirror original is not a regular file")
        if remote_sha(target)!=sha:raise RuntimeError("Kustom original PDF differs; refusing split sources")
        return True
    if existing():return "current"
    data=read_primary()
    if not isinstance(data,bytes) or not data.startswith(b"%PDF") or not 1000<=len(data)<=30000000 or hashlib.sha256(data).hexdigest()!=sha:
        raise RuntimeError("Primary PDF changed or failed mirror-source validation")
    temp=target+".reconcile-"+uuid.uuid4().hex
    try:
        with ftp.open(temp,"wx") as out:
            for offset in range(0,len(data),1024*1024):out.write(data[offset:offset+1024*1024])
        ftp.chmod(temp,0o644)
        if remote_sha(temp)!=sha:raise RuntimeError("Mirror staged SHA mismatch")
        if existing():return "current"
        # Standard SFTP rename must fail if a target exists. Do NOT use the
        # overwriting POSIX rename extension used for routine source updates.
        try:ftp.rename(temp,target)
        except OSError:
            if existing():return "current"
            raise
        if not existing():raise RuntimeError("Mirror publication missing")
        return "restored"
    finally:
        try:ftp.remove(temp)
        except FileNotFoundError:pass
