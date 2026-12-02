import json
import subprocess
import time

import campaign as run

if __name__=="__main__":
    proof=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))
    run.sha=proof["sha"]
    tag=run.sha[:8]
    ledger=run.OUT/"main-campaign.jsonl"
    while not any(json.loads(r)["label"]=="main-memos-payload" for r in ledger.read_text().splitlines()):
        time.sleep(3)
    # Read the previously committed records before checking the fixed chat path on a new database.
    run.phase("main-memos-previous-graph-cold",run.py("venv","memos_app.py","memos_dec_app_"+tag,"cold"),180)
    db="memos_dec_app2_"+tag
    good=run.phase("main-memos-app-v2",run.py("venv","memos_app.py",db),180)
    if good:run.phase("main-memos-cold-v2",run.py("venv","memos_app.py",db,"cold"),180)
    opt=run.phase("main-optuna-upsert",run.py("optuna-venv","optuna_trial.py","optuna_main_upsert_"+tag),240)
    if opt:
        run.phase("main-dashboard-http",run.py("optuna-venv","optuna_dashboard_trial.py","optuna_main_dash_"+tag),240)
    run.phase("main-mlflow37-functional",run.py("mlflow37-venv","mlflow_trial.py","mlflow_main_v37_"+tag),360)
    if opt:
        run.phase("main-optuna-pressure",run.py("optuna-venv","optuna_pressure.py","optuna_main_pressure_"+tag),900)
