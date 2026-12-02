"""Exercise independent application APIs on the original and candidate backends."""
import asyncio
import fcntl
import importlib
import json
import os
from pathlib import Path
import re
import sys
import pymysql
ROOT=Path(__file__).resolve().parents[1]
def dump(file, value):
    tmp=file.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str))
    tmp.replace(file)
async def exercise(project,db):
    assert re.fullmatch(r'case_[a-z0-9_]+',db)
    version=json.loads((ROOT/"results/main-live-verified.json").read_text())
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as sql,sql.cursor() as cur:
        cur.execute("select version()"); assert cur.fetchone()[0]==version["version"]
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
    dump(out/"verified.json",dict(project=project,build=version["sha"],scope=case.exercise.__doc__,reference_backend=reference,result=states["matrixone"]))
async def main(project,db):
    assert re.fullmatch(r"[a-z0-9_]+", project)
    with (ROOT / "results" / f".functional-{project}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sha=json.loads((ROOT / "results/main-live-verified.json").read_text())["sha"]
        for proof in (ROOT / "results").glob(f"case_{project}_*/verified.json"):
            existing=json.loads(proof.read_text())
            if existing["build"]==sha and existing["project"]==project:
                print(f"Already verified {project} in {proof.parent.name}")
                return
        att=json.loads((ROOT / "results/main-version.json").read_text())
        live=Path("/proc") / str(att["service_pid"]) / "cmdline"
        if (ROOT/"results/continuing-on-new-main.json").exists() or not live.exists() or live.read_bytes().split(b"\0")[0] != os.fsencode(att["binary"]):
            raise RuntimeError("Batch endpoint was retired")
        await exercise(project,db)
if __name__=="__main__":asyncio.run(main(*sys.argv[1:]))
