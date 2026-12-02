import json
from pathlib import Path
import subprocess
import time
import campaign as run

run.sha=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))["sha"]
start=time.monotonic()
while not (run.OUT/"rag_main_pressure_5277/cold.json").exists() and time.monotonic()-start<400:
    time.sleep(2)
run.phase("main-one-api-functional",run.py("venv","oneapi_trial.py","oneapi_main_5277c48f"),240)
