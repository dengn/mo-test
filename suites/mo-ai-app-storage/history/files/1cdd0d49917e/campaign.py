"""Run project trials serially and record each independent result against the actual build."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

R=Path(__file__).resolve().parents[1]
OUT=R/"results"
env=dict(os.environ,MEMOS_BASE_PATH=str(R/"home"),MEMOS_TEST_PASSWORD="111",MEMOS_TEST_MATRIXONE_PORT="16001",HF_HUB_OFFLINE="1",TOKENIZERS_PARALLELISM="false",MLFLOW_DISABLE_TELEMETRY="true",MLFLOW_ENABLE_SYSTEM_METRICS_LOGGING="false")
def phase(label,cmd,secs,folder=R):
    log=OUT/(label+".log")
    start=time.monotonic()
    stop=None
    with log.open("xb") as f:
        child=subprocess.Popen(cmd,stdout=f,stderr=f,cwd=folder,env=env,start_new_session=True)
        while child.poll() is None:
            cg=Path("/sys/fs/cgroup")
            inactive=int(dict(l.split() for l in (cg/"memory.stat").read_text().splitlines())["inactive_file"])
            if int((cg/"memory.current").read_text())-inactive>12*2**30:
                stop="12 GiB working set"
            v=os.statvfs(R)
            if v.f_bavail*v.f_frsize<2*2**30:stop="2 GiB disk reserve"
            if time.monotonic()-start>secs:stop=f"{secs} second harness budget"
            if stop:
                os.killpg(child.pid,signal.SIGTERM)
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL)
                break
            time.sleep(.5)
        rc=child.wait()
    row=dict(label=label,exit=rc,guard=stop,elapsed_s=time.monotonic()-start,main=sha,log=str(log))
    with (OUT/"main-campaign.jsonl").open("a") as f:
        f.write(json.dumps(row)+"\n");f.flush();os.fsync(f.fileno())
    print(json.dumps(row),flush=True)
    return rc==0 and not stop
def py(envname,script,*args):
    return [str(R/envname/"bin/python"),str(R/"bench"/script),*args]

if __name__=="__main__":
    ready=subprocess.check_output(py("venv","main_ready.py"),text=True)
    (OUT/"main-live-verified.json").write_text(ready)
    sha=json.loads(ready)["sha"]
    tag=sha[:8]
    db="memos_dec_app_"+tag
    pressure="memos_dec_pressure_"+tag
    good=phase("main-memos-contracts", [str(R/"venv/bin/python"),"-m","pytest","-q",str(R/"bench/test_native_contracts.py")],240)
    if good:
        warm=phase("main-memos-app",py("venv","memos_app.py",db),240)
        if warm:phase("main-memos-cold",py("venv","memos_app.py",db,"cold"),120)
    phase("main-optuna-functional",py("optuna-venv","optuna_trial.py","optuna_main_"+tag),240)
    phase("main-mlflow-functional",py("mlflow-venv","mlflow_trial.py","mlflow_main_"+tag),360)
    if good:
        finished=phase("main-memos-pressure",py("venv","memos_pressure.py","pressure",pressure),900)
        if finished:phase("main-memos-recovery",py("venv","memos_pressure.py","audit",pressure),450)
        phase("main-memos-volume",py("venv","memos_volume.py","memos_dec_volume_"+tag),600)
        phase("main-memos-payload",py("venv","memos_payload.py","run","memos_dec_payload_"+tag),1800)
