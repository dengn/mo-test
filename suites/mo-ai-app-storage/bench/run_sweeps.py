import json
import subprocess
import campaign as run
run.sha=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))["sha"]
for project,env in (("dashboard","optuna-venv"),("mlflow","mlflow37-venv"),("openai","agents-venv"),("adk","adk-venv"),("chatterbot","chatterbot-venv")):
    run.phase(f"main-{project}-sweep",run.py(env,"app_sweep.py",project,f"sweep_{project}_{run.sha[:8]}"),900)
