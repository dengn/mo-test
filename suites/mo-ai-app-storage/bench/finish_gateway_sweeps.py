import json,subprocess
import campaign as run
run.sha=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))["sha"]
run.phase("main-oneapi-sweep",run.py("venv","oneapi_sweep.py","oneapi_sweep_"+run.sha[:8]),600)
run.phase("main-agno-valid-session-sweep",run.py("agno-venv","app_sweep.py","agno","sweep_agno_valid_"+run.sha[:8]),600)
