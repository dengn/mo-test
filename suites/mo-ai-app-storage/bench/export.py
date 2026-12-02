"""Export verified artifacts and bounded status without depending on task-local paths."""
import csv
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
r=root/"results"
sha=json.loads((r/"main-version.json").read_text())["commit"]
short=sha[:8]
probes={"MemOS":f"memos_dec_pressure_{short}/recovery.json","Optuna":f"optuna_main_upsert_{short}/matrixone.json",
        "Optuna Dashboard":f"optuna_main_dash_{short}/dashboard-http.json","MLflow 3.7.0":f"mlflow_main_v37b_{short}/compared.json",
        "OpenAI Agents SDK":f"session_main_oai_{short}/session-comparison.json","Google ADK":"session_main_adk2_5277/session-comparison.json",
        "ChatterBot":"chat_main_fixed_5277/comparison.json"}
probes.update({"Qlib":"qlib_main_5277c48f/compared.json","Agno":"agno_main_fix_5277/compared.json","LightRAG":"rag_main_5277b/comparisons.json","One API":"oneapi_main_5277c48f/gateway.json"})
results={}
for project,rel in probes.items():
    if (r/rel).is_file():
        results[project]={"result":rel,"bytes":(r/rel).stat().st_size}
ledger=[json.loads(line) for line in (r/"main-campaign.jsonl").read_text().splitlines()]
candidates=list(csv.DictReader((r/"github-app-candidates.csv").open()))
summary=dict(matrixone=json.loads((r/"main-live-verified.json").read_text()),discovery_candidates=len(candidates),functional_paths=results,
             prior_run={"historical_selected_configurations":43,"latest_main_credit":0,"old_data_directory_available":False},
             stages=ledger,scope="Each named result belongs to the documented application path. A project functional pass is not a whole-project stress pass.")
(r/"current-status.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False))
inputs=[r/"current-status.json",r/"github-app-candidates.csv",r/"main-version.json",r/"main-live-verified.json",r/"main-campaign.jsonl",r/"main-build-2.log",r/"main-memos-pytest-v2.log",r/"memos-payload-reconciliation.json",*list((r/"memos-main-export").glob("*"))]
for item in ledger:
    f=Path(item["log"])
    if f.is_file() and f.stat().st_size<50_000_000:inputs.append(f)
for f in r.iterdir():
    if f.is_dir() and f!=r/"memos-main-export":
        inputs.extend(p for p in f.glob("*") if p.is_file() and p.suffix in (".json",".jsonl",".log") and p.stat().st_size<60_000_000)
inputs.extend((r/"app-patches").glob("*.patch"))
inputs.extend((root/"bench").glob("*.py"))
inputs.extend((root/"matrixone-sqlalchemy").glob("*.py"));inputs.append(root/"matrixone-sqlalchemy/pyproject.toml")
for p in (r/"main-adk-sessions2.log",r/"main-chatterbot-fixed.log",r/"chatterbot-model.log"):
    if p.is_file():inputs.append(p)
def hashfile(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
dest=root/f"matrixone-main-{short}-results.zip";tmp=dest.with_suffix(".tmp")
with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
    hashes={}
    for p in sorted(set(inputs)):
        key=str(p.relative_to(root)); body=p.read_bytes();z.writestr(key,body);hashes[key]=hashlib.sha256(body).hexdigest()
    z.writestr("MANIFEST.sha256.json",json.dumps(hashes,indent=2))
with zipfile.ZipFile(tmp) as z:
    assert z.testzip() is None
    assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in hashes.items())
tmp.replace(dest)
(r/"checkpoint-digest.json").write_text(json.dumps(dict(file=dest.name,sha256=hashfile(dest),members=len(hashes)+1,bytes=dest.stat().st_size),indent=2))
print(dest.name,len(results),len(candidates))
