"""Replay independent short application oracles during an existing workload's recovery."""
import csv
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from resources import resource_limit
from project_catalog import FOUNDATION,names

root=Path(__file__).resolve().parents[1]
out=root/"results"
sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
with (root.parent/"batch-15fb4995/results/main-campaign.jsonl").open() as source:
    previous=[r for r in map(json.loads,source) if r["exit"]==0 and not r["guard"] and r["label"].startswith("functional-")]
include_slow="--remaining" in sys.argv
candidates=sorted({(r["elapsed_s"],r["label"].split("-")[1]) for r in previous if include_slow or r["elapsed_s"]<120})
if include_slow:
    seen={key for _,key in candidates}
    for case in sorted((root/"bench").glob("component_*.py")):
        key=case.stem.removeprefix("component_")
        if key not in seen|{"trial","sweeps"} and (root/(key+"-venv")/"bin/python").exists():
            candidates.append((1800,key))
attempted=set()

from measurement_window import active_case

candidate_lock=(out/".functional-during-recovery.lock").open("a")
fcntl.flock(candidate_lock,fcntl.LOCK_EX if include_slow else fcntl.LOCK_EX|fcntl.LOCK_NB)
while not resource_limit(root) and (root.parent/"current-batch").resolve()==root and not (out/"continuing-on-new-main.json").exists():
    verified={json.loads(p.read_text())["project"] for p in out.glob("case_*/verified.json")}
    pending=[k for duration,k in candidates if k not in verified|attempted]
    with (root.parent/"results/verified-project-history.csv").open() as f:
        pressured={r["project"].lower() for r in csv.DictReader(f) if r["matrixone_pressure_readback_commits"]}
    with (root.parent/"results/verified-pressure-dimensions.csv").open() as f:
        paired={r["project"].lower() for r in csv.DictReader(f) if r.get("delivered_source_shared_and_capacity_commits")}
    def rank(key):
        repo=names[FOUNDATION.get(key,key)].lower()
        return (repo in paired,repo in pressured)
    pending.sort(key=rank)
    if not pending:break
    folder=active_case(out)
    if not folder:
        time.sleep(5)
        continue
    with (out/".measurement-window.lock").open("a") as gate:
        try:fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            time.sleep(1)
            continue
        if folder!=active_case(out):continue
        key=pending[0];attempted.add(key)
        with (out/"recovery-functional.log").open("a") as log:
            print(folder.name,key,flush=True,file=log)
            subprocess.run([sys.executable,root/"bench/replay_components.py",key],cwd=root,stdout=log,stderr=log)
    time.sleep(2)
