"""Revalidate original and native application cases, each in its own schema, during cold reads."""
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time
import campaign
from measurement_window import active_case
from resources import resource_limit

def main():
    root=campaign.R
    out=campaign.OUT
    campaign.sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
    owner=(out/".core-during-recovery.lock").open("a")
    fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def live():
        return (root.parent/"current-batch").resolve()==root and not (out/"continuing-on-new-main.json").exists() and not resource_limit(root)
    projects={"MemOS":"memos","upstream-ragflow":"ragflow","One-API":"one-api-0.6.10","OpenAI-Agents":"openai-agents-python","Google-ADK":"adk-python","Agno":"agno","LightRAG":"lightrag","ChatterBot":"chatterbot","Optuna-Dashboard":"optuna-dashboard","MLflow-3.7":"mlflow-3.7","Optuna":"optuna","Qlib":"qlib","upstream-katib":"katib","upstream-kfp":"kfp"}
    from project_catalog import names
    completed={x["project"].lower() for x in json.loads((root.parent/"results/exact-source-pressure-pairs.json").read_text())}
    for project in sorted(projects,key=lambda k:names.get(projects[k],"").lower() in completed):
        label="MemOS-cold" if project=="MemOS" else project
        if (out/(label+".log")).exists():continue
        while live():
            before=active_case(out)
            if before:
                with (out/".measurement-window.lock").open("a") as gate:
                    try:fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:
                        time.sleep(1)
                        continue
                    if active_case(out)!=before:continue
                    print(before.name,label,flush=True)
                    if project.startswith("upstream-"):
                        key=project.removeprefix("upstream-")
                        campaign.phase(project,campaign.py("venv",key+"_runner.py"),900)
                    else:
                        subprocess.run([sys.executable,root/"bench/verified_batch.py","--functional","--case",project],cwd=root,check=True)
                    subprocess.run([sys.executable,root/"bench/checkpoint.py"],cwd=root,check=True)
                    break
            time.sleep(2)
        if not live():break
        time.sleep(3)
if __name__=="__main__":main()
