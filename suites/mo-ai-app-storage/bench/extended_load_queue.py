"""Serialize new shared and volume trials with previous native pressure phases."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

import campaign as c
from continued_steady import PROJECTS as added
from new_steady_apps import PROJECTS as early
from remaining_steady import PROJECTS as newest
from resources import resource_limit
from node_steady import PROJECTS as node_projects
from modern_steady import PROJECTS as modern_projects

def run():
    with (c.OUT/".pipeline.lock").open("a") as gate:
        if "--parent-lock" not in sys.argv:fcntl.flock(gate,fcntl.LOCK_EX)
        c.sha=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))["sha"]
        att=json.loads((c.OUT/"main-live-verified.json").read_text())
        assert c.sha==att["sha"] and c.R.name=="batch-"+c.sha[:8]
        existing={json.loads(p.read_text())["project"] for p in c.OUT.glob("case_*/verified.json") if json.loads(p.read_text())["build"]==c.sha}
        c.env.update(PYTHONPATH=str(c.R.parent/"matrixone-sqlalchemy"),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",HF_HUB_OFFLINE="1",ANONYMIZED_TELEMETRY="false")
        phases=[("shared",n) for n in sorted((added|newest|node_projects|modern_projects) & existing)]+[("capacity",n) for n in sorted((added|early|newest|node_projects|modern_projects)&existing)]
        phases += [("capacity",n) for n in ("dashboard","mlflow","openai","adk","chatterbot","agno","qlib","llama","graph","basic","superagi") if (c.OUT/f"sweep_{n}_{c.sha[:8]}"/"readback.json").exists()]
        interpreters={"dashboard":"optuna-venv","mlflow":"mlflow37-venv","openai":"agents-venv"}
        for mode,project in phases:
            if resource_limit(c.R):break
            stage="sweep_" + ("capacity_" if mode=="capacity" else "") + project + "_" + c.sha[:8]
            if (c.OUT/stage).exists():continue
            cmd=c.py(interpreters.get(project,project+"-venv"),"capacity_sweep.py" if mode=="capacity" else "app_sweep.py",project,stage)
            c.phase(mode+"-extended-"+project,cmd,2200)
            subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)
if __name__=="__main__":run()
