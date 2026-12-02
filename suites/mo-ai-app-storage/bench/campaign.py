"""Run project trials serially and record each independent result against the actual build."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

R=Path(__file__).resolve().parents[1]
OUT=R/"results"
env=dict(os.environ,MEMOS_BASE_PATH=str(R/"home"),MEMOS_TEST_PASSWORD="111",MEMOS_TEST_MATRIXONE_PORT="16001",HF_HUB_OFFLINE="1",TOKENIZERS_PARALLELISM="false",MLFLOW_DISABLE_TELEMETRY="true",MLFLOW_ENABLE_SYSTEM_METRICS_LOGGING="false")
def save_service_proof(raw):
    if json.loads(raw)["sha"][:8]!=R.name.removeprefix("batch-"):raise ValueError("Native service belongs to another batch")
    with tempfile.NamedTemporaryFile(mode="w",dir=OUT,delete=False) as f:
        f.write(raw)
    Path(f.name).replace(OUT/"main-live-verified.json")

def phase(label,cmd,secs,folder=R):
    log=OUT/(label+".log")
    start=time.monotonic()
    stop=None
    sweep=(len(cmd)>3 and Path(cmd[1]).name in {"app_sweep.py","capacity_sweep.py","payload_probe.py"})
    workload=OUT/cmd[3] if sweep else None
    if len(cmd)>2 and Path(cmd[1]).name in {"labelstudio_field_sweep.py","lmnr_duplicate_prices.py"}:workload=OUT/cmd[2]
    queued=0.0
    last=start
    with log.open("xb") as f:
        child=subprocess.Popen(cmd,stdout=f,stderr=f,cwd=folder,env=env,start_new_session=True)
        while child.poll() is None:
            from resources import resource_limit
            stop=resource_limit(R)
            now=time.monotonic()
            if workload and (workload/"measurement-state.json").is_file():
                status=json.loads((workload/"measurement-state.json").read_text())
                if status.get("stage")=="waiting":queued+=now-last
            last=now
            if now-start-queued>secs:
                advancing=False
                if workload and (workload/"measurement-state.json").is_file():
                    state=json.loads((workload/"measurement-state.json").read_text())
                    if state.get("stage")=="recovery":
                        updates=[p.stat().st_mtime for p in [workload/"cold-progress.json",workload/"sql-recovery-activity.json",workload/"django-recovery-activity.json",workload/"measurement-state.json"] if p.is_file()]
                        advancing=bool(updates) and time.time()-max(updates)<180
                    elif state.get("stage")=="completed" and state.get("pid")==child.pid:
                        # The cold worker has returned. Let final assertions, receipt writes
                        # and interpreter shutdown finish, retaining the child's real exit status.
                        advancing=0<=time.time()-state["updated"]<180
                if not advancing:stop=f"{secs} second harness budget without ongoing cold readback progress"
            if stop:
                os.killpg(child.pid,signal.SIGTERM)
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL)
                break
            time.sleep(.5)
        rc=child.wait()
    row=dict(label=label,exit=rc,guard=stop,elapsed_s=time.monotonic()-start,waiting_for_measurement_s=queued,main=sha,log=str(log))
    with (OUT/"main-campaign.jsonl").open("a") as f:
        f.write(json.dumps(row)+"\n");f.flush();os.fsync(f.fileno())
    print(json.dumps(row),flush=True)
    return rc==0 and not stop
def py(envname,script,*args):
    return [str(R/envname/"bin/python"),str(R/"bench"/script),*args]

if __name__=="__main__":
    ready=subprocess.check_output(py("venv","main_ready.py"),text=True)
    save_service_proof(ready)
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
