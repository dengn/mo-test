import fcntl,json,time,subprocess,os
from pathlib import Path
from new_steady_apps import PROJECTS
import campaign as c
queue_lock=(c.OUT/".lifecycle.lock").open("a")
try:fcntl.flock(queue_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:raise SystemExit("another pressure queue is active")
c.sha=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))["sha"]
parent_args=(Path("/proc")/str(os.getppid())/"cmdline").read_bytes().split(b"\0")
paired=any(Path(os.fsdecode(a)).name=="pair_pipeline.py" for a in parent_args if a)
if not paired:
    while not any(json.loads(line)["label"]=="pressure-extra-superagi" for line in (c.OUT/"main-campaign.jsonl").read_text().splitlines()):
        if (c.OUT/"continuing-on-new-main.json").exists():raise SystemExit(75)
        time.sleep(3)
else:
    # The paired runner already drains all shared and capacity work synchronously.
    # A previously satisfied current-build campaign can finish immediately.
    import csv
    with (c.R.parent/"results/verified-pressure-dimensions.csv").open() as f:
        verified=list(csv.DictReader(f))
    if len(verified)==100 and all(c.sha in row["read_write_mixed_boundaries_and_retained_same_build"].split() for row in verified):
        raise SystemExit(0)
previous=c.R.parent/"batch-6674873f/results"
old_proofs={json.loads(p.read_text())["project"] for p in [*previous.glob("case_*/verified.json"),*previous.glob("native_*/verified.json")]}
tag=c.sha[:8]
if not (c.OUT/f"memos_dec_pressure_{tag}/recovery.json").exists():
    c.phase("audit-partial-MemOS",c.py("venv","memos_pressure.py","audit","memos_dec_pressure_"+tag),600)
    subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)
done=set()
while True:
    proofs={v["project"]:p for p in sorted([*c.OUT.glob("case_*/verified.json"),*c.OUT.glob("native_*/verified.json")]) if (v:=json.loads(p.read_text()))["build"]==c.sha}
    pending=sorted(proofs.keys()-done,key=lambda n:(n in old_proofs,n))
    if not pending:break
    for project in pending:
        if project in PROJECTS:
            db=f"sweep_{project}_{c.sha[:8]}"
            if not (c.OUT/db).exists():
                c.phase("steady-"+project,c.py(project+"-venv","app_sweep.py",project,db),1400)
                subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)
        name=f"lifecycle-{project}"
        path=c.OUT/f"lifecycle_{project}_{c.sha[:8]}"/"summary.json"
        if not path.exists():c.phase(name,c.py("venv","lifecycle_pressure.py","ramp",project,str(proofs[project])),1400)
        done.add(project)
        subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)

for mode,script,args in (("pressure","memos_pressure.py",["pressure"]),("volume","memos_volume.py",[]),("payload","memos_payload.py",["run"])):
    db=f"memos_dec_{mode}_{tag}_2"
    if (c.OUT/db).exists():continue
    ok=c.phase("repeat-"+mode+"-MemOS",c.py("venv",script,*args,db),1800)
    if mode=="pressure" and (c.OUT/db/"operations.jsonl").exists():
        c.phase("reconcile-repeat-MemOS",c.py("venv","memos_pressure.py","audit",db),600)
    subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)
