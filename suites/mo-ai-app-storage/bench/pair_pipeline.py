"""Run the local pinned build serially, pairing service verification with real shared and retained load."""
import csv
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

import adaptive_queue
import campaign as c
from resources import resource_limit

def main():
    root,out=c.R,c.OUT
    lock=(out/".pipeline.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    att=subprocess.check_output(c.py("venv","main_ready.py"),text=True)
    c.sha=json.loads(att)["sha"]
    assert root.name=="batch-"+c.sha[:8]
    c.save_service_proof(att)
    (out/"main-campaign.jsonl").touch(exist_ok=True)
    subprocess.run([sys.executable,root/"bench/capture_engine_provenance.py"],cwd=root,check=True)
    def run(*cmd):
        result=subprocess.run(cmd,cwd=root)
        if result.returncode==75:sys.exit(75)
        result.check_returncode()
    def snapshot():run(sys.executable,root/"bench/checkpoint.py")
    snapshot()
    from repository_steady import PROJECTS as repositories
    from application_steady import PROJECTS as workflows
    # Past complete pairs remain distinct in the history table. Start with newly wired projects.
    priority=["lmnr","promptfoo","maxkb","openagent","openfang","opensre","pezzo","quivr","storm","superduper","xsafeclaw",
              "langtrace","hayhooks","orkas","shoppinggpt","openclaw","deplao","helicone","chatui","futureagi","khoj","clawith","tracely","hermesagent"]
    supported=adaptive_queue.modern|adaptive_queue.node|adaptive_queue.continued|adaptive_queue.early|adaptive_queue.remaining|workflows|repositories
    order=list(dict.fromkeys(priority+sorted(supported)+[p.stem.removeprefix("component_") for p in sorted((root/"bench").glob("component_*.py")) if p.stem not in {"component_trial","component_sweeps"}]))
    ledger=adaptive_queue.history()
    # Avoid starting successive builds with projects fully measured on an earlier build.
    with (root.parent/"results/verified-project-history.csv").open() as f:
        prior_load={r["project"].lower() for r in csv.DictReader(f) if r["matrixone_pressure_readback_commits"]}
    from project_catalog import names,FOUNDATION
    def rank(key):
        repo=names.get(FOUNDATION.get(key,key),"").lower()
        row=ledger.get(repo,{})
        return (bool(row.get("delivered_source_shared_and_capacity_commits")),repo in prior_load,adaptive_queue.past_evidence(key,ledger))
    order.sort(key=rank)
    for key in order:
        if resource_limit(root):break
        if key in {"llama","graph","basic"} or key in supported or (root/"bench"/("component_"+key+".py")).is_file():
            run(sys.executable,root/"bench/replay_components.py",key)
        while not resource_limit(root) and adaptive_queue.step():
            if (out/"continuing-on-new-main.json").exists():return
    snapshot()
    if resource_limit(root):return
    if not (out/"MemOS-warm.log").exists():run(sys.executable,root/"bench/verified_batch.py","--functional")
    snapshot()
    for label,script in [("upstream-katib","katib_runner.py"),("upstream-ragflow","ragflow_runner.py"),("upstream-kfp","kfp_runner.py")]:
        if not (out/(label+".log")).exists():c.phase(label,c.py("venv",script),900)
        snapshot()
    while not resource_limit(root) and adaptive_queue.step():snapshot()
    if not (out/"pressure-MemOS.log").exists():run(sys.executable,root/"bench/verified_batch.py","--pressure")
    snapshot()
    if not (out/"steady-katib.log").exists():c.phase("steady-katib",c.py("venv","katib_steady.py"),3000)
    snapshot()
    run(sys.executable,root/"bench/lifecycle_queue.py")
if __name__=="__main__":main()
