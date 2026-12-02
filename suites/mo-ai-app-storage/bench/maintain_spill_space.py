"""At a phase boundary, compact completed reference data when the default MatrixOne spill margin is close."""
import datetime
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

def compact_retired_logs(root):
    out=root/"results"
    listing=out/"retired-log-archives.json"
    records=json.loads(listing.read_text()) if listing.exists() else []
    paths=sorted(root.parent.glob("batch-*/main-*/server.log"),key=lambda p:p.stat().st_size,reverse=True)
    for source in paths:
        run=source.parent
        if run.parent==root or (run/"mo-data").exists() or not (run/"mo-data.tar.gz").is_file() or source.is_symlink():continue
        attestation=run.parent/"results/main-version.json"
        if not attestation.exists():continue
        meta=json.loads(attestation.read_text())
        if str(run)!=meta["data_directory"]:continue
        cmd=Path("/proc")/str(meta["service_pid"])/"cmdline"
        if cmd.is_file() and cmd.read_bytes().split(b"\0")[0]==os.fsencode(meta["binary"]):continue
        original=source.stat()
        dest=source.with_suffix(".log.gz")
        tmp=dest.with_suffix(".part")
        digest=hashlib.sha256()
        with source.open("rb") as infile,gzip.open(tmp,"wb",compresslevel=3) as gz:
            while chunk:=infile.read(1024*1024):
                gz.write(chunk)
                digest.update(chunk)
        with gzip.open(tmp,"rb") as check:
            if hashlib.file_digest(check,"sha256").hexdigest()!=digest.hexdigest():raise IOError(str(source))
        latest=source.stat()
        if (original.st_ino,original.st_mtime_ns,original.st_size)!=(latest.st_ino,latest.st_mtime_ns,latest.st_size):
            tmp.unlink()
            continue
        tmp.replace(dest)
        records.append(dict(build=meta["commit"],original=str(source),compressed=str(dest),sha256_uncompressed=digest.hexdigest(),
                            original_bytes=original.st_size,compressed_bytes=dest.stat().st_size))
        part=listing.with_suffix(".part")
        part.write_text(json.dumps(records,indent=2))
        part.replace(listing)
        source.unlink()
        if shutil.disk_usage(root).free>=18*(1<<30):break

def main():
    root=Path(__file__).resolve().parents[1]
    out=root/"results"
    free=lambda:shutil.disk_usage(root).free
    if free()>=18*(1<<30):return
    with (out/".spill-maintenance.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        log=out/"spill-space-maintenance.jsonl"
        archived=out/"retired-log-archives.json"
        if archived.exists() and log.exists() and time.time()-log.stat().st_mtime<1800 and free()>=17*(1<<30):return
        before=free()
        subprocess.run([sys.executable,root/"bench/compact_reference.py"],cwd=root,check=True)
        if free()<18*(1<<30):
            for metadata in sorted(root.parent.glob("batch-*/results/main-version.json")):
                candidate=metadata.parent.parent
                if candidate==root or not (metadata.parent/"continuing-on-new-main.json").exists():continue
                prior=json.loads(metadata.read_text())
                run=Path(prior["data_directory"])
                if not (run/"mo-data").is_dir() or (run/"mo-data.tar.gz").exists():continue
                result=subprocess.run([sys.executable,root/"bench/compact_retired.py",prior["commit"][:8]],cwd=root,capture_output=True,text=True)
                if result.returncode:
                    with log.open("a") as f:f.write(json.dumps(dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),retired=prior["commit"],maintenance_error=result.stderr[-650:]))+"\n")
                if free()>=18*(1<<30):break
        if free()<18*(1<<30):compact_retired_logs(root)
        if free()<17*(1<<30):
            first=root.parent/"results/main-version.json"
            if first.exists():
                legacy=json.loads(first.read_text())
                data=Path(legacy["data_directory"])
                if (data/"mo-data").is_dir() and not (data/"mo-data.tar.gz").exists():
                    subprocess.run([sys.executable,root/"bench/compact_retired.py",legacy["commit"][:8]],cwd=root,check=True)
                    proof=root.parent/"results/retired-database-archive.json"
                    if proof.is_file():shutil.copyfile(proof,out/"earliest-retired-database-archive.json")
        if free()<17*(1<<30):
            with (out/".measurement-window.lock").open("a") as window:
                fcntl.flock(window,fcntl.LOCK_EX)
                repair=subprocess.run([sys.executable,root.parent/"bench/retired_native.py","maintain"],cwd=root,capture_output=True,text=True)
                with log.open("a") as entry:
                    entry.write(json.dumps(dict(retired_native=repair.stdout.splitlines(),exit=repair.returncode,error=repair.stderr[-500:]))+"\n")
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
            if target.is_dir() and not target.is_symlink() and target.stat().st_dev==root.stat().st_dev and target.stat().st_uid==os.getuid() and not compiler_active and native.is_file():
                saved=json.loads(native.read_text())["openfang"]
                with (root/saved["path"]).open("rb") as f:
                    valid=hashlib.file_digest(f,"sha256").hexdigest()==saved["sha256"]
                if valid and any((target/profile).is_dir() for profile in ("release","debug")) and (target/".rustc_info.json").exists():
                    initial=free()
                    shutil.rmtree(target)
                    removed=free()-initial
        with log.open("a") as f:
            f.write(json.dumps(dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                before=before,after=free(),reclaimed_temporary_cargo_bytes=removed))+"\n")
if __name__=="__main__":main()
