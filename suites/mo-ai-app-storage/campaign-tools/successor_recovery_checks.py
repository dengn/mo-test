"""Run distinct application functional checks in available cold-recovery windows on the selected build."""
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time

base=Path(__file__).resolve().parents[1]
batch=(base/sys.argv[1]).resolve()
out=batch/"results"
expected=json.loads((out/"batch-start.json").read_text())["commit"]
gate=(out/".successor-recovery-supervisor.lock").open("a")
fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB)
while not ((base/"current-batch").resolve()==batch and (out/"main-live-verified.json").is_file()):
    time.sleep(3)
assert json.loads((out/"main-live-verified.json").read_text())["sha"]==expected
with (out/"recovery-oracles.log").open("ab") as log:
    workers=[subprocess.Popen([batch/"venv/bin/python",batch/"bench"/script,*flags],cwd=batch,stdout=log,stderr=log)
             for script,flags in (("replay_during_recovery.py",["--remaining"]),("core_during_recovery.py",[]))]
    for worker in workers:
        if worker.wait()!=0:print("functional worker needs review",worker.args,flush=True)
