"""Build an official MatrixOne revision between measured workloads and release only this build's transient Go artifacts."""
from datetime import datetime,timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

base=Path(__file__).resolve().parents[1]
target=(base/sys.argv[1]).resolve()
old=(base/"current-batch").resolve()
assert target.parent==base and target!=old
out=target/"results"
pin=json.loads((out/"batch-start.json").read_text())
sha=pin["commit"]
src=target/"sources/matrixone-main"
assert target.name=="batch-"+sha[:8] and subprocess.check_output(["git","-C",src,"rev-parse","HEAD"],text=True).strip()==sha
def save(path,data):
    temp=path.with_suffix(".part")
    temp.write_text(json.dumps(data,indent=2))
    temp.replace(path)
def now():return datetime.now(timezone.utc).isoformat()
lock=(out/".native-build.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
if (out/"binary-sha256.txt").exists():sys.exit(0)
save(out/"native-build-running.json",dict(pid=os.getpid(),at=now(),previous=old.name,pin=sha))
save(base/"results/successor-batch.json",dict(previous=old.name,target=target.name,commit=sha,build_at_phase_boundary=True,
     finish_capacity_stage=pin.get("finish_capacity_stage")))
try:
    while not (out/"previous-workload-checkpoint.json").is_file():
        if (base/"current-batch").resolve()!=old:raise RuntimeError("previous batch changed during build preparation")
        time.sleep(2)
    toolroot=Path("/workspace/matrixone-env")
    cache=toolroot/"cache/go-build"
    upstream=cache.parent/"gopath"
    # Cache keys are immutable. Keep every pathname that predated the build, regardless of its size.
    before=set()
    for d in cache.iterdir():
        if d.is_dir() and len(d.name)==2:before.update((d.name,p.name) for p in d.iterdir())
    cmd=["make","-j2","NATIVE_BUILD_JOBS=2","build"]
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="mo-main-compile-") as work:
        env=dict(os.environ,PATH=f"{toolroot}/tools/go/bin:{toolroot}/venv/bin:"+os.environ["PATH"],
             GOCACHE=str(cache),GOMODCACHE=str(upstream/"pkg/mod"),GOPATH=str(upstream),GOWORK="off",GOTOOLCHAIN="local",
             GOMAXPROCS="2",GOFLAGS="-p=2 -mod=readonly",CMAKE_BUILD_PARALLEL_LEVEL="2",GOTMPDIR=work)
        started=now()
        with (out/"build.log").open("ab") as log:
            result=subprocess.run(cmd,cwd=src,env=env,stdout=log,stderr=subprocess.STDOUT)
    binary=src/"mo-service"
    if result.returncode:raise RuntimeError("make build returned "+str(result.returncode))
    clean=subprocess.check_output(["git","-C",src,"diff","--name-only","HEAD"],text=True)
    assert not clean,clean
    version=subprocess.check_output([binary,"--version"],text=True,stderr=subprocess.STDOUT)
    identity=next(line.partition(": ")[2] for line in version.splitlines() if line.strip().startswith("Git commit ID: "))
    assert len(identity)>=7 and subprocess.check_output(["git","-C",src,"rev-parse",identity],text=True).strip()==sha
    (out/"binary-version.txt").write_text(version)
    with binary.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    freed=count=0
    for d in cache.iterdir():
        if not d.is_dir() or len(d.name)!=2:continue
        for p in d.iterdir():
            if (d.name,p.name) in before or p.is_symlink() or not p.name.endswith("-d"):continue
            st=p.stat()
            if st.st_uid==os.getuid() and st.st_size>=1024*1024:
                p.unlink();freed+=st.st_blocks*512;count+=1
    save(out/"native-build-receipt.json",dict(pin=sha,started=started,finished=now(),command=cmd,go=version,
         go_cache_prior_paths=len(before),released_new_compiler_files=count,released_new_compiler_bytes=freed,
         binary_sha256=digest,workspace_free=shutil.disk_usage(base).free))
    marker=out/"binary-sha256.part"
    marker.write_text(digest+"  mo-service\n")
    marker.replace(out/"binary-sha256.txt")
    print(sha,digest,flush=True)
except BaseException as exc:
    save(out/"native-build-failed.json",dict(commit=sha,at=now(),error=repr(exc)))
    raise
