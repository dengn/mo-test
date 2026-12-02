"""Exercise the MLflow tracking client against the native SQL backend."""
import json
import sys
from pathlib import Path
import pymysql
from mlflow import MlflowClient
from mlflow.entities import Metric, Param, RunTag
from mlflow.tracking import fluent

ROOT=Path(__file__).resolve().parents[1]
def trial(name):
    assert name.startswith("mlflow_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as c:
        c.execute(f"CREATE DATABASE `{name}`")
    out=ROOT/"results"/name
    out.mkdir()
    results=[]
    for uri in (f"sqlite:///{out}/control.sqlite",f"mysql+pymysql://root:111@127.0.0.1:16001/{name}"):
        client=MlflowClient(tracking_uri=uri)
        eid=client.create_experiment("模型评估",artifact_location=(out/"artifacts").as_uri())
        outputs=[]
        for i in range(12):
            r=client.create_run(eid,tags={"batch":"首轮"},run_name=f"run-{i}")
            rid=r.info.run_id
            client.log_batch(rid,metrics=[Metric("loss",1/(j+i+1),1700000000000+j,j) for j in range(5)],params=[Param("model","模型🪶"),Param("trial",str(i))],tags=[RunTag("source","matrixone")])
            client.set_terminated(rid)
            saved=client.get_run(rid)
            history=sorted((v.step,v.value,v.timestamp) for v in client.get_metric_history(rid,"loss"))
            assert saved.info.status=="FINISHED" and saved.data.params["model"]=="模型🪶" and len(history)==5
            outputs.append({"name":saved.info.run_name,"params":saved.data.params,"tags":{k:saved.data.tags[k] for k in ("batch","source")},"metrics":saved.data.metrics,"history":history})
        found=client.search_runs([eid],filter_string="tags.source = 'matrixone'",max_results=100)
        assert {r.info.run_name for r in found}=={r["name"] for r in outputs}
        results.append(outputs)
    assert results[0]==results[1]
    (out/"compared.json").write_text(json.dumps(results,indent=2,ensure_ascii=False))
if __name__=="__main__":
    trial(sys.argv[1])
