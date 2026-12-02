"""Choose the next isolated workload at the existing pressure runner's phase boundary."""
import json
import csv
from project_catalog import names, FOUNDATION
import subprocess
import campaign
from resources import resource_limit
from continued_steady import PROJECTS as continued
from remaining_steady import PROJECTS as remaining
from new_steady_apps import PROJECTS as early
from modern_steady import PROJECTS as modern
from node_steady import PROJECTS as node

INTERPRETER={"memos":"venv","oneapi":"venv","lightrag":"rag-venv","katib":"venv","ragflow":"venv","kfp":"venv","dashboard":"optuna-venv","mlflow":"mlflow37-venv","openai":"agents-venv"}

def stage_name(key,mode):
    return "sweep_"+("capacity_" if mode=="capacity" else "")+key+"_"+campaign.sha[:8]

def completed(folder,mode,adaptation=None):
    proof=folder/"readback.json"
    if not proof.is_file():return False
    if adaptation is not None:
        workload=folder/"workload.json"
        if not workload.is_file():return False
        recorded=json.loads(workload.read_text())
        if recorded.get("tested_app_commit")!=adaptation["app_commit"] or recorded.get("adaptation_sha256")!=adaptation["sha256"]:return False
    row=json.loads(proof.read_text())
    if row.get("verified_write_acks",0)<=0:return False
    if mode=="capacity":return row.get("build")==campaign.sha and row.get("levels",0)>0 and bool(row.get("boundary"))
    stages=folder/"phases.json"
    if not stages.is_file():return False
    measured=json.loads(stages.read_text())
    terminal={r.get("profile") for r in measured if r.get("boundary")}
    successful={r.get("profile") for r in measured if r.get("ack",0)>0}
    return {"read","write","mixed"}<=terminal&successful and any(r.get("clients",0)>=2 and r.get("ack",0)>0 and r.get("errors")==0 for r in measured)

def history():
    where=campaign.R.parent/"results/verified-pressure-dimensions.csv"
    if not where.is_file():return {}
    with where.open() as f:return {r["project"].lower():r for r in csv.DictReader(f)}

def past_evidence(key,ledger):
    repo=names.get(FOUNDATION.get(key,key),"").lower()
    row=ledger.get(repo,{})
    return (bool(row.get("shared_and_retained_same_build")),bool(row.get("retained_capacity_commits")),bool(row.get("shared_multiclient_commits")))

def step(only_project=None):
    from repository_steady import PROJECTS as repositories
    root=campaign.R
    campaign.sha=json.loads((campaign.OUT/"main-live-verified.json").read_text())["sha"]
    assert root.name=="batch-"+campaign.sha[:8]
    if resource_limit(root):return False
    functional=json.loads((campaign.OUT/"current-status.json").read_text())["functional_projects"]
    supported=continued|remaining|early|modern|node|repositories|set(FOUNDATION)|{"chatterbot","agno","qlib","superagi"}
    from application_steady import PROJECTS as workflows
    from retrieval_steady import PROJECTS as vectors
    from service_steady import PROJECTS as services
    from polyglot_steady import PROJECTS as native
    from foundation_steady import PROJECTS as foundation_projects
    supported|=workflows|vectors|services|native|foundation_projects
    cases=sorted(key for key in supported if FOUNDATION.get(key,key) in functional and (only_project is None or key==only_project))
    env=campaign.env
    env.update(PYTHONPATH=str(root.parent/"matrixone-sqlalchemy"), OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", HF_HUB_OFFLINE="1", MPLCONFIGDIR=str(root/"cache/mpl"),TIKTOKEN_CACHE_DIR=str(root/"cache/one-api-tokenizers"),ANONYMIZED_TELEMETRY="false")
    ledger=history()
    adaptations={r["project"].lower():r for r in json.loads((campaign.OUT/"100-project-adaptations.json").read_text())}
    pressure_file=root.parent/"results/verified-project-history.csv"
    with pressure_file.open() as source:
        previous_pressure={r["project"].lower() for r in csv.DictReader(source) if r["matrixone_pressure_readback_commits"]}
    choices=[]
    for key in cases:
        repo=names[FOUNDATION.get(key,key)].lower()
        if ledger.get(repo,{}).get("delivered_source_shared_and_capacity_commits"):continue
        candidates={}
        proofs={}
        for mode in ("shared","capacity"):
            name=stage_name(key,mode)
            stages=[name,name+"_r2",name+"_r3"]
            proofs[mode]=any(completed(campaign.OUT/s,mode,adaptations[repo]) for s in stages)
            candidates[mode]=next(((i,s) for i,s in enumerate(stages) if not (campaign.OUT/s).exists() and not (campaign.OUT/("adaptive-"+mode+"-"+s+".log")).exists()),None)
        for mode,attempt in candidates.items():
            if proofs[mode] or attempt is None:continue
            if only_project and mode=="capacity" and not proofs["shared"] and candidates["shared"] is not None:continue
            retry,stage=attempt
            other="shared" if mode=="capacity" else "capacity"
            # Finish paired evidence first. Let other first attempts proceed before repeated failures.
            previous=past_evidence(key,ledger)
            # Recheck the gateway early after its documented per-IP setting was adjusted for the local workload.
            previous_gateway=key=="oneapi" and (root.parent/"batch-ec945a63/results/sweep_oneapi_ec945a63/phases.json").is_file()
            priority=(retry,not proofs[other],not previous_gateway,previous[0],repo in previous_pressure,previous[1:],mode=="capacity",key)
            choices.append((priority,mode,key,stage))
    if not choices:return False
    _,mode,key,stage=min(choices)
    if key=="superduper":env["LD_LIBRARY_PATH"]=str(root.parent/"cache/superduper-mysql/root/usr/lib/x86_64-linux-gnu")
    cmd=campaign.py(INTERPRETER.get(key,key+"-venv"),"capacity_sweep.py" if mode=="capacity" else "app_sweep.py",key,stage)
    if not (root/INTERPRETER.get(key,key+"-venv")/"bin/python").exists():
        raise FileNotFoundError(cmd[0])
    campaign.phase("adaptive-"+mode+"-"+stage,cmd,2400)
    checkpoint=subprocess.run(["python3",str(root/"bench/checkpoint.py")])
    if checkpoint.returncode==75:raise SystemExit(75)
    checkpoint.check_returncode()
    return True
if __name__=="__main__":step()
