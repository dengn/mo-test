"""Compare a real five-point MLflow metric history with direct SQL on the running build."""
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import shutil

from mlflow import MlflowClient
from mlflow.entities import Metric
import pymysql

from app_sweep import create

root=Path(__file__).resolve().parents[1]
out=root/"results"
live=json.loads((out/"main-live-verified.json").read_text())
name="sweep_mlflow_top_boundary_"+live["sha"][:8]+"_1"
folder=out/name
points=[[n,1/(n+1),1700000000000+n] for n in range(5)]

def write_and_read(uri):
    client=MlflowClient(tracking_uri=uri)
    experiment=client.create_experiment("指标历史",artifact_location=folder.as_uri())
    run=client.create_run(experiment,run_name="five-points").info.run_id
    client.log_batch(run,metrics=[Metric("loss",value,stamp,step) for step,value,stamp in points])
    client.set_terminated(run)
    reader=MlflowClient(tracking_uri=uri)
    assert reader.get_run(run).info.status=="FINISHED"
    try:
        values=[[v.step,v.value,v.timestamp] for v in reader.get_metric_history(run,"loss")]
    except Exception as exc:
        if "top spill disk budget exceeded" not in str(exc):raise
        return run,dict(outcome="top spill rejected",message=str(exc))
    assert values==points
    return run,dict(outcome="all five returned",values=values)

def test():
    create(name)
    _,reference=write_and_read(f"sqlite:///{folder}/control.sqlite")
    assert reference["outcome"]=="all five returned"
    run,via_client=write_and_read("mysql+pymysql://root:111@127.0.0.1:16001/"+name)
    sql=("SELECT metrics.`key`,metrics.value,metrics.timestamp,metrics.step,metrics.is_nan,metrics.run_uuid FROM metrics "
         "WHERE metrics.run_uuid=%s AND metrics.`key`=%s ORDER BY metrics.timestamp,metrics.step,metrics.value LIMIT 0,%s")
    trials=[]
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=name,autocommit=True) as db,db.cursor() as c:
        c.execute("SELECT COUNT(*) FROM metrics WHERE run_uuid=%s AND `key`=%s",(run,"loss"))
        assert c.fetchone()==(5,)
        for limit in (16384,16385,25001,16384):
            parameters=(run,"loss",limit)
            c.execute("EXPLAIN VERBOSE "+sql,parameters)
            plan=[r[0] for r in c.fetchall()]
            try:
                c.execute(sql,parameters)
                values=[[int(r[3]),r[1],int(r[2])] for r in c.fetchall()]
                assert values==points
                outcome=dict(outcome="all five returned",values=values)
            except pymysql.err.OperationalError as exc:
                if exc.args[0]!=3015 or "top spill disk budget exceeded" not in str(exc):raise
                outcome=dict(outcome="top spill rejected",code=exc.args[0],message=exc.args[1])
            trials.append(dict(sql_limit=limit,plan=plan,**outcome))
    assert trials[0]["outcome"]==trials[-1]["outcome"]=="all five returned"
    assert via_client["outcome"]==trials[2]["outcome"]
    record=dict(at=datetime.now(timezone.utc).isoformat(),build=live["sha"],binary_sha256=live["binary_sha256"],
                database=name,disk_free_bytes=shutil.disk_usage(root).free,matched_rows=5,
                sqlite_reference=reference,mlflow_default=via_client,parameterized_sql=sql,direct_sql=trials)
    (folder/"verified.json").write_text(json.dumps(record,indent=2))
    print(live["sha"],[r["outcome"] for r in trials],flush=True)

if __name__=="__main__":
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        assert root==(root.parent/"current-batch").resolve()
        folder.mkdir()
        test()
