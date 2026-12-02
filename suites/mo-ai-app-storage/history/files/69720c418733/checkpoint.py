"""Snapshot verified case evidence without database files, artifacts or server logs."""
import csv,fcntl,hashlib,json,zipfile,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/"results"
snapshot_lock=(out/".checkpoint.lock").open("a")
fcntl.flock(snapshot_lock,fcntl.LOCK_EX)
base=root.parent
att=json.loads((out/"main-live-verified.json").read_text())
sha=att["sha"]
ledger=[json.loads(line) for line in (out/"main-campaign.jsonl").read_text().splitlines()]
labels={"MemOS-cold":("memos","MOS chat plus persisted user, cube and association"),"Optuna":("optuna","trials, suggestions and intermediate values"),"Optuna-Dashboard":("optuna-dashboard","dashboard HTTP study and notes"),"MLflow-3.7":("mlflow-3.7","tracking client and metric histories"),"OpenAI-Agents":("openai-agents-python","SQLAlchemySession operations"),"Google-ADK":("adk-python","sessions, state and events"),"ChatterBot":("chatterbot","training and best-match responses"),"Qlib":("qlib","model training and experiment records"),"Agno":("agno","agent turns with persisted sessions"),"LightRAG":("lightrag","native vector storage integration"),"One-API":("one-api-0.6.10","HTTP model gateway and persisted credentials")}
newdirs={"llama":"llama-index","graph":"langgraph","basic":"basic-memory","aichat":"ai-chatbot"}
def rev(repo):
    return subprocess.check_output(["git","-C",str(root/"sources"/repo),"rev-parse","HEAD"],text=True).strip()
cases={}
for row in ledger:
    if row["label"] in labels and row["exit"]==0 and row["main"]==sha and row["guard"] is None:
        repo,scope=labels[row["label"]]
        cases[repo]={"scope":scope,"commit":rev(repo),"proof":str(Path(row["log"]).relative_to(root))}
for proof in sorted(out.glob("case_*/verified.json")):
    value=json.loads(proof.read_text())
    if value["build"]!=sha:continue
    repo=newdirs.get(value["project"],value["project"])
    cases[repo]={"scope":value["scope"],"commit":rev(repo),"proof":str(proof.relative_to(root))}
for proof in sorted(out.glob("native_*/verified.json")):
    v=json.loads(proof.read_text())
    if v["build"]==sha:
        cases[v["project"]]={"scope":v["scope"],"commit":rev(v["project"]),"proof":str(proof.relative_to(root))}
summary={"matrixone":att,"checked_at":json.loads((out/"main-version.json").read_text())["checked_at"],"candidates":len(list(csv.DictReader((base/"results/github-app-candidates.csv").open()))),"functional_project_count":len(cases),"functional_projects":cases,"stages":ledger}
(out/"current-status.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False))
subprocess.run(["python3",str(root/"bench/coverage.py")],check=True)
items={}
def add(p,name):
    if p.is_file():items[name]=p
for file in [out/"requested-main.txt",out/"main-version.json",out/"main-live-verified.json",out/"current-status.json",out/"main-campaign.jsonl",out/"build.log"]:
    add(file,"results/"+file.name)
for row in ledger:
    p=Path(row["log"])
    if row["label"] not in ("pressure-One-API",):add(p,"results/"+p.name)
for extra in ("100-project-coverage.csv","counts.json","native-schema-probes.jsonl","pinned-schema-inventory.jsonl","ref-recheck.txt","ref-recheck.time","graphiti-contracts-02.log"):
    add(out/extra,"results/"+extra)
for p in out.glob("ref-*.txt"):add(p,"results/"+p.name)
for p in out.glob("ref-*.time"):add(p,"results/"+p.name)
for p in out.glob("native_*/*.log"):add(p,str(p.relative_to(root)))
for p in (root/"bench").glob("*.sh"):add(p,"bench/"+p.name)
for p in out.glob("functional-*.log"):add(p,"results/"+p.name)
for p in sorted(out.glob("*/*")):
    if p.suffix in [".json",".jsonl"] and p.stat().st_size<70_000_000:
        add(p,str(p.relative_to(root)))
for p in (root/"bench").glob("*.py"):add(p,"bench/"+p.name)
for p in (base/"matrixone-sqlalchemy").glob("*"):
    if p.suffix in (".py",".toml"):add(p,"matrixone-sqlalchemy/"+p.name)
for p in (base/"results/app-patches").glob("*.patch"):add(p,"patches/"+p.name)
for p in (out/"app-patches").glob("*.patch"):add(p,"patches/"+p.name)
for p in (root/"bench").glob("*.cjs"):add(p,"bench/"+p.name)
for p in (root/"npm-prisma5").glob("*.prisma"):add(p,"npm-prisma5/"+p.name)
for p in out.glob("case_anythingllm*/matrixone-schema.sql"):add(p,str(p.relative_to(root)))
for p in (root/"bench").glob("*.go"):add(p,"bench/"+p.name)
add(base/"results/memos-main-export/memos.patch","patches/MemOS.patch")
for name in ("github-app-candidates.csv","github-implementation-evidence.jsonl"):add(base/"results"/name,"catalog/"+name)
archive=root/("matrixone-main-"+sha[:8]+"-results.zip")
tmp=archive.with_suffix(".tmp")
with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
    checks={}
    for n,p in sorted(items.items()):
        data=p.read_bytes();z.writestr(n,data);checks[n]=hashlib.sha256(data).hexdigest()
    z.writestr("manifest-sha256.json",json.dumps(checks,indent=2))
with zipfile.ZipFile(tmp) as z:
    assert z.testzip() is None
    assert all(hashlib.sha256(z.read(n)).hexdigest()==v for n,v in checks.items())
tmp.replace(archive)
print(len(cases),archive.name)
