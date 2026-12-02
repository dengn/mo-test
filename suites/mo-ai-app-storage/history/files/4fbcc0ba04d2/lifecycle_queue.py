import fcntl,json,time,subprocess
import campaign as c
queue_lock=(c.OUT/".lifecycle.lock").open("a")
try:fcntl.flock(queue_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:raise SystemExit("another pressure queue is active")
c.sha=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))["sha"]
while not any(json.loads(line)["label"]=="pressure-extra-superagi" for line in (c.OUT/"main-campaign.jsonl").read_text().splitlines()):time.sleep(3)
done=set()
while True:
    proofs={v["project"]:p for p in sorted([*c.OUT.glob("case_*/verified.json"),*c.OUT.glob("native_*/verified.json")]) if (v:=json.loads(p.read_text()))["build"]==c.sha}
    pending=sorted(proofs.keys()-done)
    if not pending:break
    for project in pending:
        name=f"lifecycle-{project}"
        path=c.OUT/f"lifecycle_{project}_{c.sha[:8]}"/"summary.json"
        if not path.exists():c.phase(name,c.py("venv","lifecycle_pressure.py","ramp",project,str(proofs[project])),1400)
        done.add(project)
        subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)
