import json
import subprocess
import time
import campaign as run

if __name__=="__main__":
    proof=json.loads(subprocess.check_output(run.py("venv","main_ready.py"),text=True))
    run.sha=proof["sha"]
    tag=run.sha[:8]
    while not any(json.loads(l)["label"]=="main-optuna-pressure" for l in (run.OUT/"main-campaign.jsonl").read_text().splitlines()):time.sleep(2)
    run.phase("main-mlflow37-compatible",run.py("mlflow37-venv","mlflow_trial.py","mlflow_main_v37b_"+tag),240)
    run.phase("main-chatterbot",run.py("chatterbot-venv","chatterbot_trial.py","chat_main_"+tag),240)
    run.phase("main-openai-sessions",run.py("agents-venv","async_sessions.py","openai","session_main_oai_"+tag),180)
    run.phase("main-adk-sessions",run.py("adk-venv","async_sessions.py","adk","session_main_adk_"+tag),180)
