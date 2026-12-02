import hashlib,json,os,secrets,subprocess
from pathlib import Path
import pymysql
root=Path(__file__).resolve().parents[1]
out=root/"results"
version=json.loads(subprocess.check_output([str(root/"venv/bin/python"),str(root/"bench/main_ready.py")],text=True))
tests=["TestGetExperiment","TestCreateExperiment","TestListExperiments_Pagination","TestListExperiments_Pagination_Descend","TestListExperiments_Pagination_LessThanPageSize","TestCreateExperiment_DifferentNamespaces","TestDeleteExperiment"]
name="native_kfp_"+version["sha"][:8]+"_"+secrets.token_hex(2)
folder=out/name
folder.mkdir()
result={}
for t in tests:
    db=name+"_"+hashlib.sha256(t.encode()).hexdigest()[:6]
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as c,c.cursor() as cur:cur.execute(f"create database `{db}`")
    for kind in ("sqlite","matrixone"):
        env=os.environ.copy()
        if kind=="matrixone":env["KFP_MATRIXONE_EXPERIMENT_TEST_DSN"]=f"root:111@tcp(127.0.0.1:16001)/{db}?parseTime=true&charset=utf8mb4"
        cmd=[str(root/"bins/kfp-experiment.test"),"-test.v","-test.run=^"+t+"$"]
        proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env,timeout=80)
        (folder/(kind+"-"+t+".log")).write_text(proc.stdout)
        good=proc.returncode==0 and ("--- PASS: "+t+" ") in proc.stdout
        result[t+"-"+kind]={"name":t,"db":db if kind=="matrixone" else ":memory:","exit":proc.returncode,"passed":good}
        (folder/"tests.json").write_text(json.dumps(result,indent=2))
        if not good:raise RuntimeError((t,kind,proc.stdout[-1800:]))
(folder/"verified.json").write_text(json.dumps(dict(project="kfp",build=version["sha"],scope="Kubeflow Pipelines experiment-store creation, retrieval, namespaces, ordered pagination and deletion on both its original in-memory SQLite tests and private MatrixOne schemas.",cases=tests),indent=2))
