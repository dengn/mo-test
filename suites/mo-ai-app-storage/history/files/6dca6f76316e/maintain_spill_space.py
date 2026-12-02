"""At a phase boundary, compact completed reference data when the default MatrixOne spill margin is close."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

def main():
    root=Path(__file__).resolve().parents[1]
    out=root/"results"
    free=lambda:shutil.disk_usage(root).free
    if free()>=17*(1<<30):return
    with (out/".spill-maintenance.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        log=out/"spill-space-maintenance.jsonl"
        if log.exists() and time.time()-log.stat().st_mtime<1800:return
        before=free()
        subprocess.run([sys.executable,root/"bench/compact_reference.py"],cwd=root,check=True)
        removed=0
        if free()<17*(1<<30):
            # This cargo target was created solely for the already-verified workload binary.
            target=Path("/tmp/mo-openfang-steady-build")
            compiler_active=False
            for proc in Path("/proc").glob("[0-9]*/comm"):
                try:
                    if proc.read_text().strip() in {"cargo","rustc"} and proc.with_name("stat").read_text().split(") ",1)[1].split()[0]!="Z":
                        compiler_active=True
                except (FileNotFoundError,ProcessLookupError,PermissionError):continue
            native=out/"package-versions/native-binaries.json"
            if target.is_dir() and not target.is_symlink() and target.stat().st_uid==os.getuid() and not compiler_active and native.is_file():
                saved=json.loads(native.read_text())["openfang"]
                with (root/saved["path"]).open("rb") as f:
                    valid=hashlib.file_digest(f,"sha256").hexdigest()==saved["sha256"]
                if valid and (target/"release").is_dir() and (target/".rustc_info.json").exists():
                    initial=free()
                    shutil.rmtree(target)
                    removed=free()-initial
        with log.open("a") as f:
            f.write(json.dumps(dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                before=before,after=free(),reclaimed_temporary_cargo_bytes=removed))+"\n")
if __name__=="__main__":main()
