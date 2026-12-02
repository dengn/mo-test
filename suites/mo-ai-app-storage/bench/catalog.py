"""Export a de-duplicated working list with a relevant first-party source per project."""
import csv
import json
import subprocess
from pathlib import Path

root=Path(__file__).resolve().parents[1]
out=root/"results"
rows=[json.loads(line) for f in ("github-pinned-candidates.jsonl","github-additional-candidates.jsonl") for line in (out/f).open()]
licenses={"MIT","Apache-2.0","BSD-2-Clause","BSD-3-Clause","GPL-3.0","LGPL-3.0","AGPL-3.0","MPL-2.0"}
omit=set("""getredash/redash dagster-io/dagster judge0/judge0 jeecgboot/jeecgboot seaweedfs/seaweedfs vxcontrol/pentagi kestra-io/kestra lintsinghua/deepaudit apache/airflow conductor-oss/conductor t8y2/dbx laradock/laradock triggerdotdev/trigger.dev dagucloud/dagu syngnat/gonavi ghostwright/phantom melgarafael/deskcommcrm groupultra/telegram-search samugit83/redamon jamwithai/production-agentic-rag-course coleam00/local-ai-packaged""".split())
records={}
for repo,local,path,license_id in [
    ("google/adk-python","adk-python","src/google/adk/sessions/database_session_service.py","Apache-2.0"),
    ("optuna/optuna-dashboard","optuna-dashboard","optuna_dashboard/_storage_url.py","MIT"),
    ("gunthercox/ChatterBot","chatterbot","chatterbot/storage/sql_storage.py","BSD-3-Clause")]:
    src=root/"sources"/local
    assert (src/path).is_file()
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=src,text=True).strip()
    records[repo.lower()]=[repo,sha,license_id,f"https://github.com/{repo}/blob/{sha}/{path}","SQL storage implementation"]
ref=next(x for x in rows if x["repository"]=="langchain-ai/langgraph")
assert "import sqlite3" in (out/"langgraph-checkpoint-sqlite-source.py").read_text()
records["langchain-ai/langgraph"]=[ref["repository"],ref["commit"],ref["license"],"https://github.com/langchain-ai/langgraph/blob/"+ref["commit"]+"/libs/checkpoint-sqlite/langgraph/checkpoint/sqlite/__init__.py","SQLite checkpoints implementation"]
for r in rows:
    repo=r["repository"]
    if repo.lower() in omit or repo.lower() in records or not r.get("manifest") or r["license"] not in licenses or r["archived"]:continue
    m=r["manifest"];sha=r["commit"]
    records[repo.lower()]=[repo,sha,r["license"],f"https://github.com/{repo}/blob/{sha}/{m['path']}","deployment or dependency manifest; runtime usage pending verification"]
with (out/"github-app-candidates.csv").open("w") as f:
    w=csv.writer(f);w.writerow(["project","commit","license","source","evidence_scope"]);w.writerows(records.values())
print(len(records))
