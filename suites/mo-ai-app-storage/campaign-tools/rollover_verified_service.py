"""Rotate the single test service only after the previous workloads release it."""
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

base=Path(__file__).resolve().parents[1]
old,new=[(base/arg).resolve() for arg in sys.argv[1:]]
assert old.parent==new.parent==base and (old/"results/main-live-verified.json").is_file()
out=new/"results"
pin=json.loads((out/"batch-start.json").read_text())["commit"]
assert new.name=="batch-"+pin[:8]
lock=(base/"results/.service-rotation.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX)
if (out/"main-live-verified.json").exists():sys.exit(0)
marker=out/"binary-sha256.txt"
while not marker.exists():
    time.sleep(5)
binary=new/"sources/matrixone-main/mo-service"
assert hashlib.sha256(binary.read_bytes()).hexdigest()==marker.read_text().split()[0]
assert pin==subprocess.check_output(["git","-C",str(binary.parent),"rev-parse","HEAD"],text=True).strip()
# Verify both the binary identity and the local selector before touching the service.
built=subprocess.check_output([binary,"--version"],text=True,stderr=subprocess.STDOUT)
commit=next(line.partition(": ")[2] for line in built.splitlines() if line.strip().startswith("Git commit ID: "))
assert len(commit)>=7 and pin.startswith(commit)
with contextlib.ExitStack() as stack:
    gate=stack.enter_context((old/"results/.pipeline.lock").open("a"))
    fcntl.flock(gate,fcntl.LOCK_EX)
    if (base/"current-batch").resolve()!=old:raise RuntimeError("Another batch is active")
    measurement=stack.enter_context((old/"results/.measurement-window.lock").open("a"))
    fcntl.flock(measurement,fcntl.LOCK_EX)
    activity=stack.enter_context((old/"results/.endpoint-activity.lock").open("a"))
    fcntl.flock(activity,fcntl.LOCK_EX)
    for path in sorted((old/"results").glob(".functional-*.lock")):
        f=stack.enter_context(path.open("a"))
        fcntl.flock(f,fcntl.LOCK_EX)
    # The old serial runner has yielded. Finish any independent two-record wiring check or reference run.
    (old/"results/continuing-on-new-main.json").write_text(json.dumps(dict(target=pin,at=datetime.now(timezone.utc).isoformat())))
    while True:
        active=[]
        for proc in Path("/proc").glob("[0-9]*"):
            try:
                args=(proc/"cmdline").read_bytes().split(b"\0")
                if len(args)<2 or not Path(os.fsdecode(args[0])).name.startswith("python"):continue
                if Path(os.fsdecode(args[1])).name not in {"adapter_smoke.py","replay_components.py","component_trial.py"}:continue
                if (proc/"cwd").resolve()==old or str(old) in os.fsdecode(args[1]):
                    active.append(proc.name)
            except (OSError,RuntimeError):continue
        if not active:break
        time.sleep(1)
    for location in sorted(old.iterdir()):
        if location.name.endswith("-venv") or location.name.startswith("npm-") or location.name in ("venv","bins","cache","go-openagent","php-geoflow","rust-openfang"):
            dest=new/location.name
            if not dest.exists():dest.symlink_to(location.resolve(),target_is_directory=True)
    (new/"home").mkdir(exist_ok=True)
    for source in sorted((old/"sources").iterdir()):
        dest=new/"sources"/source.name
        if source.name!="matrixone-main" and not dest.exists():dest.symlink_to(source.resolve(),target_is_directory=True)
    shutil.copytree(old/"bench",new/"bench",dirs_exist_ok=True,ignore=shutil.ignore_patterns("__pycache__"))
    for path in ("app-patches","package-versions","pinned-schemas","dependency-lock-patches"):
        if (old/"results"/path).is_dir():shutil.copytree(old/"results"/path,out/path,dirs_exist_ok=True)
    for name in ("mindshub-component-licenses.json","mindshub-submodule.json","tested-source-licenses.json","tested-patch-application.json"):
        src=old/"results"/name
        if src.is_file():shutil.copyfile(src,out/name)
    req=urllib.request.Request("https://api.github.com/repos/matrixorigin/matrixone/git/ref/heads/main",headers={"Cache-Control":"no-cache"})
    with urllib.request.urlopen(req,timeout=25) as response:observed=json.load(response)
    (out/"upstream-at-launch.json").write_text(json.dumps(observed,indent=2))
    (out/"ref-at-rollover.txt").write_text(observed["object"]["sha"]+"\n")
    # Phase selection uses the ref pinned at batch start. A later push is retained separately.
    oldout=old/"results"
    notice=oldout/"continuing-on-new-main.json"
    notice.write_text(json.dumps(dict(target=pin,at=datetime.now(timezone.utc).isoformat())))
    subprocess.run(["python3",old/"bench/checkpoint.py"],check=True)
    subprocess.run([old/"venv/bin/python",old/"bench/retire_previous.py",old],check=True)
    with (out/"launch.log").open("a") as log:
        service=subprocess.Popen([new/"venv/bin/python",new/"bench/launch_main.py"],cwd=new,stdout=log,stderr=log,start_new_session=True)
    subprocess.run([new/"venv/bin/python",new/"bench/main_ready.py"],cwd=new,check=True)
    pending=base/".current-batch-next"
    pending.symlink_to(new,target_is_directory=True)
    pending.replace(base/"current-batch")
with (out/"pipeline.log").open("a") as log:
    pipeline=subprocess.run([new/"venv/bin/python",new/"bench/pair_pipeline.py"],cwd=new,stdout=log,stderr=log)
    if pipeline.returncode==75 and ((out/"continuing-on-new-main.json").is_file() or (base/"results/completed-campaign.json").is_file()):
        sys.exit(0)
    pipeline.check_returncode()
