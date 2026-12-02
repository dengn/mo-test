import json
import sys
from pathlib import Path
import numpy as np
import pymysql
import qlib
from qlib.workflow import R
from sklearn.linear_model import Ridge

ROOT=Path(__file__).resolve().parents[1]
def run(name):
    assert name.startswith("qlib_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as con,con.cursor() as c:c.execute(f"CREATE DATABASE `{name}`")
    out=ROOT/"results"/name;out.mkdir()
    data=out/"provider";data.mkdir()
    train=np.random.default_rng(91).normal(size=(256,5));y=train@np.arange(5)+1
    results=[]
    for uri in (f"sqlite:///{out}/original.db",f"mysql+pymysql://root:111@127.0.0.1:16001/{name}"):
        qlib.init(provider_uri=str(data),exp_manager={"class":"MLflowExpManager","module_path":"qlib.workflow.expm","kwargs":{"uri":uri,"default_exp_name":"实验"}})
        records=[]
        for alpha in (0.1,1.,4.):
            model=Ridge(alpha=alpha).fit(train,y)
            score=float(np.mean((y-model.predict(train))**2))
            with R.start(experiment_name="regularization"):
                R.log_params(model="ridge",alpha=alpha)
                R.log_metrics(mse=score)
                rec=R.get_recorder();rid=rec.id
            loaded=R.get_recorder(recorder_id=rid,experiment_name="regularization")
            assert loaded.list_metrics()["mse"]==score
            assert float(loaded.list_params()["alpha"])==alpha
            records.append((alpha,score))
        results.append(records)
    assert results[0]==results[1]
    (out/"compared.json").write_text(json.dumps(results))
if __name__=="__main__":run(sys.argv[1])
