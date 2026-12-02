import fcntl,json,time,subprocess
from new_steady_apps import PROJECTS
import campaign as c
queue_lock=(c.OUT/".lifecycle.lock").open("a")
try:fcntl.flock(queue_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:raise SystemExit("another pressure queue is active")
c.sha=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))["sha"]
while not any(json.loads(line)["label"]=="pressure-extra-superagi" for line in (c.OUT/"main-campaign.jsonl").read_text().splitlines()):time.sleep(3)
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
