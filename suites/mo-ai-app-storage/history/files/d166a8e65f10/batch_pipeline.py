"""Run all accepted programs on the newly launched revision and separate each pressure phase."""
import json,subprocess,sys,fcntl,os,time
from pathlib import Path
import campaign as c
root=c.R; out=c.OUT
lock=(out/".pipeline.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
v=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))
(out/"main-live-verified.json").write_text(json.dumps(v))
(out/"main-campaign.jsonl").touch(exist_ok=True)
c.sha=v["sha"]
def run(*args):
    return subprocess.run(list(map(str,args)),cwd=root,check=True)
def checkpoint():run("python3",root/"bench/checkpoint.py")
run(root/"venv/bin/python",root/"bench/replay_components.py","honcho","holmesgpt","dbgpt","serviette","mindshub","octop","besser","bisheng","metagpt","astrbot","lumina","semantica","memoryforge")
run(root/"venv/bin/python",root/"bench/extended_load_queue.py","--parent-lock")
run(root/"venv/bin/python",root/"bench/verified_batch.py","--functional")
checkpoint()
run(root/"venv/bin/python",root/"bench/replay_components.py")
for label,script in [("upstream-katib","katib_runner.py"),("upstream-ragflow","ragflow_runner.py"),("upstream-kfp","kfp_runner.py"),("source-ddl","schema_probe.py")]:
    c.phase(label,c.py("venv",script),900)
    checkpoint()
run(root/"venv/bin/python",root/"bench/verified_batch.py","--pressure")
checkpoint()
run(root/"venv/bin/python",root/"bench/extra_pressure_batch.py")
c.phase("steady-katib",c.py("venv","katib_steady.py"),3000)
checkpoint()
run(root/"venv/bin/python",root/"bench/extended_load_queue.py","--parent-lock")
run(root/"venv/bin/python",root/"bench/lifecycle_queue.py")
