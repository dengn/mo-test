import json
import subprocess
import time
import campaign as run
run.sha=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))["sha"]
while not any(json.loads(l)["label"]=="main-chatterbot-sweep" for l in (run.OUT/"main-campaign.jsonl").read_text().splitlines()):time.sleep(2)
run.env.update(AGNO_TELEMETRY="false")
for name,env in (("qlib","qlib-venv"),("agno","agno-venv")):
    run.phase(f"main-{name}-functional",run.py(env,f"{name}_trial.py",f"{name}_main_{run.sha[:8]}"),240)
