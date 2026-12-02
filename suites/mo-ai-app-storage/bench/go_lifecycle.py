"""Repeat validated native Go application workflows and check cold state using a new connection."""
import hashlib,json,os,subprocess
from pathlib import Path
import pymysql
ROOT=Path(__file__).resolve().parents[1]
RAG_TEST="TestChatSessionDAOListAgentSessionsOrdersByUpdateTimeDesc"
KFP_TEST="TestGetExperiment"
def physical_name(project,base):
    if project=="ragflow":
        return base+"_"+hashlib.sha256(RAG_TEST.encode()).hexdigest()[:12]
    return base

def oracle(project,proof):
    if project=="katib":
        return proof["matched"]
    if project=="kfp":
        assert KFP_TEST in proof["cases"]
        return [["123e4567-e89b-12d3-a456-426655440000","experiment1","AVAILABLE"]]
    assert RAG_TEST in proof["cases"]
    return [["session-new",3000],["session-middle",2000],["session-old",1000]]

def run(project,base,db,folder):
    env=os.environ.copy()
    if project=="katib":
        env.update(DB_USER="root",DB_PASSWORD="111",KATIB_MYSQL_DB_HOST="127.0.0.1",KATIB_MYSQL_DB_PORT="16001",KATIB_MYSQL_DB_DATABASE=db)
        for phase in ("warm","cold"):
            result=subprocess.check_output([str(ROOT/"bins/katib-trial"),phase],env=env,text=True)
            (folder/(phase+".json")).write_text(result)
        return json.loads(result)
    if project=="kfp":
        env["KFP_MATRIXONE_EXPERIMENT_TEST_DSN"]=f"root:111@tcp(127.0.0.1:16001)/{db}?parseTime=true&charset=utf8mb4"
        binary="kfp-experiment.test";test=KFP_TEST
        sql="SELECT UUID,Name,StorageState FROM experiments ORDER BY UUID"
        cwd=ROOT
    else:
        env["RAGFLOW_MATRIXONE_TEST_PREFIX"]=base
        binary="ragflow-dao.test";test=RAG_TEST
        sql="SELECT id,update_time FROM api_4_conversation WHERE dialog_id='agent-1' ORDER BY update_time DESC"
        cwd=ROOT/"sources/ragflow/internal/dao"
    result=subprocess.check_output([str(ROOT/"bins"/binary),"-test.v","-test.run=^"+test+"$"],env=env,text=True,cwd=cwd,stderr=subprocess.STDOUT)
    (folder/"go-test.log").write_text(result)
    assert "--- PASS: "+test+" " in result
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=db) as conn,conn.cursor() as cur:
        cur.execute(sql)
        return [list(row) for row in cur.fetchall()]
