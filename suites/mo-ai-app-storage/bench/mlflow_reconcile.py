"""Locate every failed write by its unique run name, including partial transactions."""
import json
import sys
from pathlib import Path
import pymysql

root=Path(__file__).resolve().parents[1]
name=sys.argv[1]
out=root/"results"/name
events=list(map(json.loads,(out/"events.jsonl").read_text().splitlines()))
writes={row[1] for row in events if row[0]=="intent" and row[2]=="write"}
errors={row[1]:row[2] for row in events if row[0]=="error"}
acks={row[1] for row in events if row[0]=="ack"}
receipts=json.loads((out/"run-ids.json").read_text())
with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=name) as db,db.cursor(pymysql.cursors.DictCursor) as c:
    c.execute("SELECT run_uuid,name,status FROM runs")
    runs={row["name"]:row for row in c.fetchall()}
    resolved={}
    for i in sorted(writes):
        run=runs.get(f"r{i}")
        if i in acks:
            assert run and run["run_uuid"]==receipts[str(i)] and run["status"]=="FINISHED"
        else:
            assert i in errors
            row={"error":errors[i],"run":run}
            if run:
                for table in ("params","metrics","latest_metrics","tags"):
                    c.execute(f"SELECT * FROM {table} WHERE run_uuid=%s",(run["run_uuid"],));row[table]=c.fetchall()
            resolved[i]=row
    assert len(runs)==1+sum(f"r{i}" in runs for i in writes)
(out/"failed-write-reconciliation.json").write_text(json.dumps(resolved,ensure_ascii=False,indent=2,default=str))
print(json.dumps({"verified":len(receipts),"failed_writes":len(resolved),"failed_with_committed_run":sum(r['run'] is not None for r in resolved.values())}))
