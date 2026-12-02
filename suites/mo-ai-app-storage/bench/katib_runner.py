import json,os,subprocess,time
from pathlib import Path
import pymysql
root=Path(__file__).resolve().parents[1]
version=json.loads(subprocess.check_output([str(root/"venv/bin/python"),str(root/"bench/main_ready.py")],text=True))
db="native_katib_"+version["sha"][:8]
out=root/"results"/db
out.mkdir(exist_ok=False)
binary=root/"bins/katib-trial"
start=time.monotonic()
while not binary.is_file() and time.monotonic()-start<300:time.sleep(1)
with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as sql,sql.cursor() as cur:cur.execute(f"CREATE DATABASE `{db}`")
env=dict(os.environ,DB_USER="root",DB_PASSWORD="111",KATIB_MYSQL_DB_HOST="127.0.0.1",KATIB_MYSQL_DB_PORT="16001",KATIB_MYSQL_DB_DATABASE=db)
for phase in ("warm","cold"):
    with (out/(phase+".log")).open("w") as f:
        result=subprocess.check_output([str(binary),phase],env=env,stderr=f,text=True,timeout=90)
    (out/(phase+".json")).write_text(result)
a=json.loads((out/"warm.json").read_text())
b=json.loads((out/"cold.json").read_text())
assert a==b and len(b)==14
(out/"verified.json").write_text(json.dumps(dict(project="katib",build=version["sha"],scope="Katib native Go measurement store. Register 36 microsecond training metrics, delete one trial and validate filters and every surviving interval value from a new process.",matched=b),ensure_ascii=False,indent=2))
