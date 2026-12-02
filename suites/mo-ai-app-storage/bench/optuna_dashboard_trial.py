"""Exercise real Dashboard HTTP endpoints with an isolated MatrixOne study."""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server, WSGIRequestHandler

import optuna
import optuna_dashboard
from optuna_trial import provision, storage

ROOT=Path(__file__).resolve().parents[1]
class Server(ThreadingMixIn,WSGIServer):
    daemon_threads=True
    request_queue_size=128

class Quiet(WSGIRequestHandler):
    def log_message(self,format,*args): pass

def open_app(s):
    server=make_server("127.0.0.1",0,optuna_dashboard.wsgi(s),server_class=Server,handler_class=Quiet)
    t=threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    return server

def rpc(server,path,body=None,method=None):
    url=f"http://127.0.0.1:{server.server_port}"+path
    request=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else None,method=method,headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(request,timeout=45) as r:
        data=r.read()
        return r.status,json.loads(data) if data else None

def validate(name):
    out=ROOT/"results"/name
    out.mkdir()
    provision(name)
    results=[]
    for url in (f"sqlite:///{out}/control.sqlite",f"matrixone+pymysql://root:111@127.0.0.1:16001/{name}"):
        s=optuna.storages.RDBStorage(url)
        srv=open_app(s)
        try:
            code,body=rpc(srv,"/api/studies",{"study_name":"评估🪶","directions":["minimize"]},"POST")
            assert code==201
            study=optuna.load_study(storage=s,study_name="评估🪶")
            for i in range(10):
                trial=study.ask()
                trial.suggest_float("eta",0,1)
                study.tell(trial,float(i))
            sid=body["study_summary"]["study_id"]
            code,listing=rpc(srv,"/api/studies")
            assert code==200 and any(x["study_name"]=="评估🪶" for x in listing["study_summaries"])
            detail=rpc(srv,f"/api/studies/{sid}")[1]
            assert len(detail["trials"])==10
            code,_=rpc(srv,f"/api/studies/{sid}/note",{"version":1,"body":"比较结果🪶"},"PUT")
            assert code==204
        finally:
            srv.shutdown();srv.server_close()
            s.remove_session();s.engine.dispose()
        cold=optuna.storages.RDBStorage(url)
        srv=open_app(cold)
        try:
            code,detail=rpc(srv,f"/api/studies/{sid}")
            note=optuna_dashboard.get_note(optuna.load_study(storage=cold,study_name="评估🪶"))
            assert code==200 and note=="比较结果🪶"
            values=[t["values"] for t in detail["trials"]]
            results.append(dict(study="评估🪶",values=values,note=note))
        finally:
            srv.shutdown();srv.server_close()
            cold.remove_session();cold.engine.dispose()
    assert results[0]==results[1]
    (out/"dashboard-http.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=="__main__":
    validate(sys.argv[1])
