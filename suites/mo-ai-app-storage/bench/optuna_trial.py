"""Compare persisted real optimization trials from SQLite and MatrixOne via RDBStorage."""
import json
import math
import sys
from pathlib import Path
import optuna
import pymysql

root=Path(__file__).resolve().parents[1]
def storage(name):
    return optuna.storages.RDBStorage(f"matrixone+pymysql://root:111@127.0.0.1:16001/{name}")

def provision(name):
    assert name.startswith("optuna_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db:
        with db.cursor() as c:
            c.execute(f"CREATE DATABASE `{name}`")

def objective(trial):
    x=trial.suggest_float("learning_rate",0.0001,1.0,log=True)
    width=trial.suggest_int("width",1,16)
    act=trial.suggest_categorical("activation",["relu","tanh","线性"])
    trial.set_user_attr("description",{"unicode":"试验🧭","nil":None,"switch":False})
    loss=(math.log(x)+1.5)**2+width/32+(act=="relu")
    trial.report(loss+1,0)
    trial.report(loss,1)
    if trial.number%7==3: raise optuna.TrialPruned()
    return loss

def values(study):
    return [dict(number=t.number,state=t.state.name,values=t.values,params=t.params,
                 distributions={k:optuna.distributions.distribution_to_json(v) for k,v in t.distributions.items()},
                 attrs=t.user_attrs,intermediate=t.intermediate_values) for t in study.trials]

def check(name):
    provision(name)
    out=root/"results"/name
    out.mkdir()
    baseline=f"sqlite:///{out/'original.sqlite'}"
    for backend,dest in (("original",baseline),("matrixone",storage(name))):
        study=optuna.create_study(storage=dest,study_name="matrixone AI search",sampler=optuna.samplers.RandomSampler(seed=211),direction="minimize")
        study.optimize(objective,n_trials=25)
        reopened=optuna.load_study(study_name=study.study_name,storage=dest)
        assert values(study)==values(reopened)
        (out/(backend+".json")).write_text(json.dumps(values(reopened),sort_keys=True,ensure_ascii=False))
    assert (out/"original.json").read_bytes()==(out/"matrixone.json").read_bytes()

if __name__=="__main__":
    check(sys.argv[1])
