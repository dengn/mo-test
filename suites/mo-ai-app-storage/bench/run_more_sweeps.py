import json,subprocess,time
import campaign as run
run.sha=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))["sha"]
while not any(json.loads(l)["label"]=="main-one-api-functional" for l in (run.OUT/"main-campaign.jsonl").read_text().splitlines()):time.sleep(2)
for project,env in [("agno","agno-venv"),("qlib","qlib-venv")]:
    run.phase(f"main-{project}-sweep",run.py(env,"app_sweep.py",project,f"sweep_{project}_{run.sha[:8]}"),900,folder=run.R/"sources"/project)
