"""Exercise independent application APIs on the original and candidate backends."""
import asyncio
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
async def main(project,db):
    assert re.fullmatch(r'case_[a-z0-9_]+',db)
    version=json.loads((ROOT/"results/main-live-verified.json").read_text())
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as sql,sql.cursor() as cur:
        cur.execute("select version()"); assert cur.fetchone()[0]==version["version"]
        cur.execute(f"create database `{db}`")
    out=ROOT/"results"/db
    out.mkdir()
    case=importlib.import_module("component_"+project)
    states={}
    for kind,url in [("sqlite","sqlite+aiosqlite:///"+str(out/"reference.sqlite")),("matrixone","matrixone+asyncmy://root:111@127.0.0.1:16001/"+db)]:
        data=await case.exercise(url,out,kind)
        dump(out/(kind+".json"),data)
        states[kind]=data
    assert states["sqlite"]==states["matrixone"],"application result diverged from reference"
    from native_tables import audit_schema
    dump(out/"native-tables.json",audit_schema(db))
    dump(out/"verified.json",dict(project=project,build=version["sha"],scope=case.exercise.__doc__,result=states["matrixone"]))
if __name__=="__main__":asyncio.run(main(*sys.argv[1:]))
