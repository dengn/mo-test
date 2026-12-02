"""Measure Katib's actual metric DAO as concurrent read, write and mixed traffic; reconcile acknowledgements."""
import json,os,subprocess,time
from pathlib import Path
import pymysql
from lifecycle_pressure import record
from resources import resource_limit
root=Path(__file__).resolve().parents[1]
v=json.loads(subprocess.check_output([str(root/"venv/bin/python"),str(root/"bench/main_ready.py")],text=True))
schema="steady_katib_"+v["sha"][:8]
out=root/"results"/schema
out.mkdir()
with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as conn,conn.cursor() as c:c.execute(f"CREATE DATABASE `{schema}`")
env=dict(os.environ,DB_USER="root",DB_PASSWORD="111",KATIB_MYSQL_DB_HOST="127.0.0.1",KATIB_MYSQL_DB_PORT="16001",KATIB_MYSQL_DB_DATABASE=schema,GOMAXPROCS="4")
binary=root/"bins/katib-steady"
def level(profile,width):
    f=out/f"{profile}-{width}.json"
    with f.open("w") as output,(out/"katib.log").open("a") as log:
        proc=subprocess.Popen([str(binary),profile,str(width)],env=env,stdout=output,stderr=log)
        start=time.monotonic()
        while proc.poll() is None:
            limit=resource_limit(root)
            if limit or time.monotonic()-start>90:
                proc.terminate();proc.wait(timeout=6);raise RuntimeError(limit or "90-second timeout")
            time.sleep(.25)
    assert proc.returncode==0
    return json.loads(f.read_text()) if profile!="init" else {}
level("init",1)
journal={};metrics=[]
for profile in ("read","write","mixed"):
    best=0;stalls=0
    for width in (1,2,4,8,16,32,64,128,256,512,1024):
        try:r=level(profile,width)
        except Exception as err:
            metrics.append(dict(profile=profile,clients=width,stop=str(err)));break
        for ack in r.pop("Writes") or []:
            assert ack["Trial"] not in journal
            journal[ack["Trial"]]=ack["Value"]
        qps=r["Success"]/r["Seconds"];stalls=stalls+1 if width>=4 and qps<=best*1.05 else 0
        best=max(best,qps);r["goodput_per_second"]=qps
        r["boundary"]="native operation error" if r["Errors"] else "two concurrency increases below 5% gain" if stalls>=2 else None
        metrics.append(r);record(out/"levels.json",metrics)
        if r["boundary"]:break
with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=schema) as conn,conn.cursor() as c:
    c.execute("SELECT trial_name, value, metric_name, DATE_FORMAT(time,'%Y-%m-%d %H:%i:%s.%f') FROM observation_logs")
    rows=c.fetchall()
actual={}
for key,value,metric,stamp in rows:
    assert metric=="loss" and stamp=="2026-01-01 10:20:02.123456" and key not in actual
    actual[key]=value
assert actual.pop("seed")=="1"
missing=[k for k,v in journal.items() if actual.get(k)!=v]
extras=sorted(set(actual)-journal.keys())
audit=dict(sha=v["sha"],profile="Katib DAO steady-state read/write/mixed",acknowledged_writes=len(journal),cold_persisted=len(actual),missing_or_wrong=missing,unacknowledged_rows=extras,levels=metrics)
record(out/"reconciliation.json",audit)
assert not missing and not extras and journal, audit
record(out/"readback.json",audit)
