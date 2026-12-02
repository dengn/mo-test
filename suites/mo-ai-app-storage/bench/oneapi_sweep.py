import concurrent.futures
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
import pymysql
from oneapi_trial import Model,R,rpc
from http.server import ThreadingHTTPServer

def run(name):
    assert name.startswith("oneapi_sweep_") and name.replace("_","").isalnum()
    out=R/"results"/name;out.mkdir()
    login=dict(user="root",password="111",host="127.0.0.1",port=16001,autocommit=True)
    with pymysql.connect(**login) as con,con.cursor() as c:c.execute(f"CREATE DATABASE `{name}`")
    admin=secrets.token_hex(16);key=secrets.token_hex(16)
    with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    env=dict(os.environ,TIKTOKEN_CACHE_DIR=str(R/"cache/one-api-tokenizers"),PORT=str(port),LISTEN_HOST="127.0.0.1",INITIAL_ROOT_ACCESS_TOKEN=admin,INITIAL_ROOT_TOKEN=key,SESSION_SECRET=secrets.token_hex(32),SQL_DSN=f"root:111@tcp(127.0.0.1:16001)/{name}?charset=utf8mb4&parseTime=True&loc=UTC")
    phases=[]; receipts=[]; serial=0
    with ThreadingHTTPServer(("127.0.0.1",0),Model) as mock,(out/"service.log").open("x") as f:
        mock.calls=[];threading.Thread(target=mock.serve_forever,daemon=True).start()
        proc=subprocess.Popen([R/"bins/one-api-loopback"],cwd=out,env=env,stdout=f,stderr=f)
        try:
            for _ in range(100):
                if proc.poll() is not None:raise RuntimeError("gateway startup failed")
                try:
                    if rpc(port,"/api/status")["success"]:break
                except OSError:pass
                time.sleep(.25)
            body=rpc(port,"/api/channel/",admin,dict(type=1,name="bench",status=1,key="local",models="gpt-3.5-turbo",group="default",base_url=f"http://127.0.0.1:{mock.server_port}"));assert body["success"],body
            with (out/"ops.jsonl").open("x",buffering=1) as journal:
                lock=threading.Lock()
                def emit(obj):
                    with lock:journal.write(json.dumps(obj)+"\n")
                for profile in ("read-tokens","issue-token","relay","mixed"):
                    best=0;stalled=0
                    for width in (1,4,8,16,32,64,128):
                        errors=[];lat=[]
                        barrier=threading.Barrier(width+1);deadline=[0.]
                        def worker():
                            nonlocal serial
                            barrier.wait()
                            while time.perf_counter()<deadline[0]:
                                with lock:i=serial;serial+=1
                                start=time.perf_counter()
                                method=("read-tokens","issue-token","relay")[i%3] if profile=="mixed" else profile
                                emit(["intent",i,method])
                                try:
                                    if method=="read-tokens":
                                        b=rpc(port,"/api/token/",admin);assert b["success"] and isinstance(b["data"],list)
                                    elif method=="issue-token":
                                        b=rpc(port,"/api/token/",admin,dict(name=f"t{i}",expired_time=-1,remain_quota=5000));assert b["success"],b.get("message")
                                    else:
                                        answer=rpc(port,"/v1/chat/completions","Bearer sk-"+key,dict(model="gpt-3.5-turbo",messages=[dict(role="user",content=f"q{i}")]))
                                        assert answer["choices"][0]["message"]["content"]==f"回声 q{i}"
                                    lat.append(time.perf_counter()-start);receipts.append((i,method));emit(["ack",i])
                                except Exception as e:
                                    errors.append(repr(e));emit(["error",i,repr(e)]);return
                        with concurrent.futures.ThreadPoolExecutor(width) as pool:
                            fs=[pool.submit(worker) for _ in range(width)]
                            start=time.perf_counter();deadline[0]=start+4;barrier.wait()
                            for future in fs:future.result()
                        elapsed=time.perf_counter()-start
                        rate=len(lat)/elapsed;stalled=stalled+1 if width>=16 and rate<=best*1.05 else 0;best=max(best,rate)
                        row=dict(profile=profile,clients=width,acked=len(lat),errors=len(errors),first_error=errors[:1],qps=rate,seconds=elapsed)
                        phases.append(row);(out/"phases.json").write_text(json.dumps(phases,indent=2));os.fsync(journal.fileno())
                        if errors or stalled>=2:break
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            mock.shutdown()
    with pymysql.connect(**login,database=name) as con,con.cursor() as c:
        c.execute("SELECT name FROM tokens");names={t[0] for t in c.fetchall()}
        created={f"t{i}" for i,m in receipts if m=="issue-token"}
        assert created<=names
        (out/"persisted.json").write_text(json.dumps(dict(token_acks=len(created),native_tokens=len(names),unknown_token_names=sorted(names-created-{"Initial Root Token"}),relayed=sum(m=="relay" for _,m in receipts),mock_calls=len(mock.calls))))
if __name__=="__main__":run(sys.argv[1])
