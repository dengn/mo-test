"""Exercise independent application APIs on the original and candidate backends."""
import asyncio
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import sys
import pymysql
ROOT=Path(__file__).resolve().parents[1]
def source_identity(project):
    from project_catalog import FOUNDATION,names
    catalog=ROOT/"results/100-project-adaptations.json"
    if not catalog.is_file():return {}
    repo=names[FOUNDATION.get(project,project)].lower()
    entry=next(row for row in json.loads(catalog.read_text()) if row["project"].lower()==repo)
    digest=entry["sha256"]
    artifact=entry["artifact"] or ""
    if artifact.startswith("patches/"):
        patch=next(p for p in (ROOT/"results/app-patches"/Path(artifact).name,ROOT.parent/"results/app-patches"/Path(artifact).name) if p.is_file())
        digest=hashlib.sha256(patch.read_bytes()).hexdigest()
    return dict(tested_app_commit=entry["app_commit"],adaptation_sha256=digest)

def matching_proof(project,sha):
    source=source_identity(project)
    out=ROOT/"results"
    revised=(out/(project+"-field-compatibility")/"revisions.json").is_file() or (out/(project+"-catalog")/"source-change.json").is_file()
    for path in out.glob(f"case_{project}_*/verified.json"):
        previous=json.loads(path.read_text())
        if previous["build"]!=sha or previous["project"]!=project:continue
        if "tested_app_commit" in previous:
            if all(previous.get(k)==v for k,v in source.items()):return path
        elif not revised:return path

def dump(file, value):
    tmp=file.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str))
    tmp.replace(file)
async def exercise(project,db):
    assert re.fullmatch(r'case_[a-z0-9_]+',db)
    source=source_identity(project)
    version=json.loads((ROOT/"results/main-live-verified.json").read_text())
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as sql,sql.cursor() as cur:
        cur.execute("SELECT VERSION(), git_version()")
        sql_version,sql_commit=cur.fetchone()
        assert sql_version==version["version"] and len(sql_commit)>=7 and version["sha"].startswith(sql_commit)
        cur.execute(f"create database `{db}`")
    out=ROOT/"results"/db
    out.mkdir()
    case=importlib.import_module("component_"+project)
    states={}
    reference=getattr(case,"REFERENCE_BACKEND","sqlite")
    for kind,url in [(reference,"sqlite+aiosqlite:///"+str(out/"reference.sqlite")),("matrixone","matrixone+asyncmy://root:111@127.0.0.1:16001/"+db)]:
        data=await case.exercise(url,out,kind)
        dump(out/(kind+".json"),data)
        states[kind]=data
    assert states[reference]==states["matrixone"],"application result diverged from reference"
    from native_tables import audit_schema
    dump(out/"native-tables.json",audit_schema(db))
    assert source==source_identity(project),"Application source changed during the oracle"
    dump(out/"verified.json",dict(project=project,build=version["sha"],binary_sha256=version["binary_sha256"],sql_git_commit=sql_commit,**source,scope=case.exercise.__doc__,reference_backend=reference,result=states["matrixone"]))
async def main(project,db):
    assert re.fullmatch(r"[a-z0-9_]+", project)
    with (ROOT / "results" / f".functional-{project}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sha=json.loads((ROOT / "results/main-live-verified.json").read_text())["sha"]
        proof=matching_proof(project,sha)
        if proof:
            print(f"Already verified {project} in {proof.parent.name}")
            return
        att=json.loads((ROOT / "results/main-version.json").read_text())
        live=Path("/proc") / str(att["service_pid"]) / "cmdline"
        if (ROOT/"results/continuing-on-new-main.json").exists() or not live.exists() or live.read_bytes().split(b"\0")[0] != os.fsencode(att["binary"]):
            raise RuntimeError("Batch endpoint was retired")
        await exercise(project,db)
if __name__=="__main__":asyncio.run(main(*sys.argv[1:]))
