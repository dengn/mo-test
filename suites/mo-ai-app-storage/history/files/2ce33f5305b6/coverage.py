import csv,json,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/"results"
tag_sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
tag=tag_sha[:8]
from project_catalog import names
probes={"memos":f"memos_dec_pressure_{tag}/recovery.json","optuna":f"optuna_main_pressure_{tag}/cold.json","lightrag":f"rag_main_pressure_{tag}/cold.json","one-api-0.6.10":f"oneapi_sweep_{tag}/persisted.json"}
for name in ("kag","llmgraphbuilder","everos","maibot","deeptutor","evidently","opensre","agentsbuilder","archon","chatbox","langwatch","librechat","ogam","honcho","holmesgpt","dbgpt","serviette","mindshub","astrbot","lumina","memoryforge","semantica","octop","besser","bisheng","metagpt"):probes[name]=f"sweep_{name}_{tag}/readback.json"
probes["ai-chatbot"]=f"sweep_aichat_{tag}/readback.json"
probes["katib"]=f"steady_katib_{tag}/readback.json"
for key,stem in {"optuna-dashboard":"dashboard","mlflow-3.7":"mlflow","openai-agents-python":"openai","adk-python":"adk","chatterbot":"chatterbot","agno":"agno","qlib":"qlib","llama-index":"llama","langgraph":"graph","basic-memory":"basic","superagi":"superagi"}.items():
    probes[key]=f"sweep_{stem}_{tag}/readback.json"
from repository_steady import PROJECTS as python_projects
from node_steady import PROJECTS as node_projects
from application_steady import PROJECTS as workflow_projects
from retrieval_steady import PROJECTS as vectors
from service_steady import PROJECTS as services
from polyglot_steady import PROJECTS as native
for name in python_projects|node_projects|workflow_projects|vectors|services|native:
    probes[name]=f"sweep_{name}_{tag}/readback.json"
probes["katib"]=f"steady_katib_{tag}/readback.json"
probes["label-studio"]=f"sweep_labelstudio_{tag}/readback.json"
probes["agent-service-toolkit"]=f"sweep_toolkit_{tag}/readback.json"
current=json.loads((out/"current-status.json").read_text())
catalog=list(csv.DictReader((root.parent/"results/github-app-candidates.csv").open()))
ddlfile=out/'native-schema-probes.jsonl'
ddlmap={r['project'].lower():r for r in map(json.loads,ddlfile.read_text().splitlines())} if ddlfile.exists() else {}
verified={names[n].lower():(n,r) for n,r in current['functional_projects'].items() if n in names}
rows=[]
for entry in catalog:
    repo=entry["project"].lower();n,r=verified.get(repo,(None,{}));sweep=probes.get(n)
    orig={"memos":"memos","optuna":"optuna","lightrag":"lightrag","one-api-0.6.10":"oneapi","katib":"katib"}.get(n)
    candidates=[]
    if sweep:
        initial=Path(sweep)
        if initial.parent.name.startswith("sweep_"):
            shared=initial.parent.name
        else:
            shared=f"sweep_{orig}_{tag}" if orig else None
        if shared:
            for suffix in ("","_r2","_r3"):
                folder=out/(shared+suffix)
                p=folder/"readback.json"
                if not p.is_file():continue
                row=json.loads(p.read_text())
                if row.get("verified_write_acks",0)<=0:continue
                stage=folder/"phases.json"
                healthy=stage.is_file() and any(x.get("clients",0)>=2 and x.get("ack",0)>0 and x.get("errors")==0 for x in json.loads(stage.read_text()))
                rank=0 if healthy else 2
                changes=out/(n+"-field-compatibility")/"revisions.json"
                if healthy and n in {"openclaw","chatui","gruai","orkas"} and changes.is_file():
                    change=json.loads(changes.read_text())
                    if change.get("shared_after")==str(p.relative_to(out)) and change.get("capacity_after"):
                        rank=-1
                candidates.append((rank,p))
            for suffix in ("","_r2","_r3"):
                p=out/(shared.replace("sweep_","sweep_capacity_",1)+suffix)/"readback.json"
                if p.is_file() and json.loads(p.read_text()).get("verified_write_acks",0)>0:candidates.append((3,p))
        if not initial.parent.name.startswith("sweep_") and (out/initial).is_file():candidates.append((1,out/initial))
    sweep=str(min(candidates,key=lambda v:v[0])[1].relative_to(out)) if candidates else None
    lifecycle=None
    for p in out.glob("lifecycle_*/summary.json"):
        v=json.loads(p.read_text()); key={"llama":"llama-index","basic":"basic-memory","graph":"langgraph"}.get(v["project"],v["project"])
        if v["total"]>0 and v["sha"]==tag_sha and key in names and names[key].lower()==repo:lifecycle=str(p.relative_to(out))
    ddl=ddlmap.get(repo,{}).get("tables",[])
    rows.append([entry["project"],entry["commit"],r.get("commit",""),r.get("scope",""),r.get("proof",""),sweep or "",lifecycle or "",sum(t["created"] for t in ddl),len(ddl)])
with (out/'100-project-coverage.csv').open('w') as f:
    w=csv.writer(f);w.writerow(["project","candidate_commit","tested_app_commit","verified_feature","functional_proof","pressure_readback","lifecycle_pressure","isolated_schema_creates","isolated_schema_attempts"]);w.writerows(rows)
totals=dict(candidate_projects=len(rows),application_functional=sum(bool(r[4]) for r in rows),application_pressure_with_readback=sum(bool(r[5] or r[6]) for r in rows),isolated_ddl_projects=sum(bool(r[7]) for r in rows),isolated_ddl_tables=sum(r[7] for r in rows))
assert totals["application_functional"]==current["functional_project_count"]
(out/'counts.json').write_text(json.dumps(totals,indent=2));print(json.dumps(totals))
