"""Run a retained-size trial during a serial queue boundary, or yield the service to its prepared successor."""
import json
import os
import sys
from pathlib import Path
import campaign as c
from resources import resource_limit

def handoff():
    target=c.R.parent/"batch-15fb4995"
    if not (target/"results/binary-sha256.txt").is_file():
        return False
    out=c.OUT/"deferred-to-next-batch.json"
    completed=[p.parent.name for p in c.OUT.glob("lifecycle_*/summary.json")]
    out.write_text(json.dumps(dict(previous=c.sha,next=json.loads((target/"results/batch-start.json").read_text())["commit"],completed_lifecycle_folders=sorted(completed),reason="verified successor build available at a completed queue boundary"),indent=2))
    return True

def run():
    c.sha=json.loads((c.OUT/"main-live-verified.json").read_text())["sha"]
    if handoff():return 75
    c.env.update(PYTHONPATH=str(c.R.parent/"matrixone-sqlalchemy"),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",HF_HUB_OFFLINE="1",ANONYMIZED_TELEMETRY="false")
    for app in ("holmesgpt","octop","honcho","dbgpt","serviette","mindshub","besser","metagpt","bisheng"):
        stage=f"sweep_capacity_{app}_{c.sha[:8]}"
        if (c.OUT/stage).exists() or not any(c.OUT.glob(f"case_{app}_*/verified.json")):continue
        if resource_limit(c.R):break
        c.phase("retained-boundary-"+app,c.py(app+"-venv","capacity_sweep.py",app,stage),2200)
        break
    return 75 if handoff() else 0

if __name__=="__main__":sys.exit(run())
