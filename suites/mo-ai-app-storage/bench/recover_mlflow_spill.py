"""Preserve a constrained-sort failure, release this campaign's Go build cache and rerun the MLflow oracle."""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import campaign
from component_trial import dump
from measurement_window import active_case

root=campaign.R
out=campaign.OUT
campaign.sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
tag=campaign.sha[:8]
lock=(out/".mlflow-recovery.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX if "--after-native" in sys.argv else fcntl.LOCK_EX|fcntl.LOCK_NB)
name="MLflow-3.7-r2"
if (out/(name+".log")).exists():raise SystemExit(0)
assert "top spill disk budget exceeded" in (out/"MLflow-3.7.log").read_text()
cache=Path("/workspace/matrixone-env/cache/go-build")
today=dt.datetime(2026,12,1,6,36,tzinfo=dt.timezone.utc).timestamp()
def free_bytes():return shutil.disk_usage(root).free
def active_compiler():
    for f in Path("/proc").glob("[0-9]*/comm"):
        try:comm=f.read_text().strip()
        except (OSError,PermissionError):continue
        if comm in {"go","compile","link","gcc","g++","cc1","cc1plus","rustc","cargo","ld","ld.lld"}:
            try: state=(f.parent/"stat").read_text().split(") ",1)[1].split()[0]
            except FileNotFoundError:continue
            if state!="Z":return True
    return False
def live():return (root.parent/"current-batch").resolve()==root and not (out/"continuing-on-new-main.json").exists()
def ragflow_finished():
    return any(r["label"]=="upstream-ragflow" and r["main"]==campaign.sha for r in map(json.loads,(out/"main-campaign.jsonl").read_text().splitlines()))
while live() and (not ragflow_finished() or active_compiler()):time.sleep(5)
if not live():raise SystemExit(75)
previous=out/"mlflow-spill-recovery.json"
if previous.is_file():
    for attempt in range(1,100):
        destination=out/f"mlflow-spill-recovery-{attempt:02}.json"
        if not destination.exists():
            destination.write_bytes(previous.read_bytes())
            break
existing="--existing-space" in sys.argv
before=free_bytes()
freed=0
count=0
files=[]
for bucket in (() if existing else cache.iterdir()):
    if bucket.is_symlink() or not re.fullmatch(r"[0-9a-f]{2}",bucket.name):continue
    for p in bucket.iterdir():
        if not re.fullmatch(r"[0-9a-f]{64}-d",p.name) or p.is_symlink():continue
        t=p.stat()
        if t.st_uid!=os.getuid() or t.st_mtime<today or t.st_size<1024*1024:continue
        files.append((t.st_blocks*512,p))
for blocks,p in sorted(files,reverse=True):
    if free_bytes()>=19*2**30 or active_compiler():break
    p.unlink();freed+=blocks;count+=1
data=dict(initial_disk_free_bytes=before,final_disk_free_bytes=free_bytes(),threshold_bytes=16*2**30,removed_cache_files=count,
          cache_allocated_bytes=freed,cache=str(cache),owned_build_files_since_utc="2026-12-01T06:36:00Z",
          source="pkg/vm/process/execution_resource_budget.go: automaticSpillDiskCap",
          first_log="MLflow-3.7.log",remote_build=campaign.sha)
dump(out/"mlflow-spill-recovery.json",data)
if not existing and free_bytes()<16*2**30+2**28:
    subprocess.run([sys.executable,root/"bench/compact_reference.py"],check=True,cwd=root)
if not existing and free_bytes()<16*2**30+2**28:
    subprocess.run([sys.executable,root/"bench/compact_retired.py","6674873f","15fb4995"],check=True,cwd=root)
if not existing and free_bytes()<16*2**30+2**28:raise RuntimeError("MLflow needs more automatic spill margin on LOCAL filesystem")
while live():
    if active_case(out):
        with (out/".measurement-window.lock").open("a") as gate:
            try:fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                time.sleep(1);continue
            if not active_case(out):continue
            if existing and free_bytes()<16*2**30+(8<<20):
                time.sleep(1)
                continue
            data["using_existing_free_space"]=existing
            data["retry_start_disk_free_bytes"]=free_bytes()
            campaign.env.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
            ok=campaign.phase(name,campaign.py("mlflow37-venv","mlflow_trial.py","mlflow_main_v37_"+tag+"_r2"),500)
            data.update(retry_passed=ok,retry_log=name+".log",retry_disk_free_bytes=free_bytes())
            dump(out/"mlflow-spill-recovery.json",data)
            subprocess.run([sys.executable,root/"bench/checkpoint.py"],check=True,cwd=root)
            raise SystemExit(0 if ok else 1)
    time.sleep(3)
