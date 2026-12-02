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
    for project in ["OpenAI-Agents","Google-ADK","Agno","LightRAG","ChatterBot","One-API","Optuna-Dashboard","MLflow-3.7","Optuna","Qlib","upstream-katib","upstream-kfp","upstream-ragflow","MemOS"]:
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
