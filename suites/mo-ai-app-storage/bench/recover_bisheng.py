"""Reconcile a previously completed warm run whose cold checker was stopped at the host limit."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import pymysql
from component_trial import dump
from component_bisheng import exercise
from native_tables import audit_schema

root = Path(__file__).resolve().parents[1]
out = root/"results"
build=json.loads((out/"main-live-verified.json").read_text())
folder=out/("case_bisheng_"+build["sha"][:8]+"_2")
with (out/".functional-bisheng.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    if (folder/"verified.json").exists():sys.exit(0)
    assert (folder/"matrixone-bisheng-cold.log").exists() and (folder/"sqlite.json").exists()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111") as con,con.cursor() as cur:
        cur.execute("SELECT VERSION()")
        assert cur.fetchone()[0] == build["version"]
    receipt=folder/"matrixone-project.json"
    env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(root/"sources/bisheng/src/backend"),str(root.parent/"matrixone-sqlalchemy")]),BISHENG_CASE_URL="matrixone+pymysql://root:111@127.0.0.1:16001/"+folder.name,BISHENG_RECEIPT=str(receipt))
    with (folder/"matrixone-bisheng-recovery.log").open("w") as log:
        subprocess.run([sys.executable,str(root/"bench/bisheng_case.py"),"cold"],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=250)
    records=json.loads(receipt.read_text())
    assert records==json.loads((folder/"sqlite.json").read_text())
    dump(folder/"matrixone.json",records)
    dump(folder/"native-tables.json",audit_schema(folder.name))
    dump(folder/"verified.json",dict(project="bisheng",build=build["sha"],scope=exercise.__doc__,reference_backend="sqlite",result=records,recovered_cold=True))
