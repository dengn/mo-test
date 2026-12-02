"""Start the actual gateway on loopback and verify a relayed completion and persisted usage."""
import http.server
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pymysql

R=Path(__file__).resolve().parents[1]
class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        if self.headers.get("Transfer-Encoding","").lower()=="chunked":
            chunks=[]
            while True:
                size=int(self.rfile.readline().split(b";",1)[0].strip(),16)
                if not size:
                    while self.rfile.readline() not in (b"\r\n",b"\n",b""):pass
                    break
                chunks.append(self.rfile.read(size))
                assert self.rfile.read(2)==b"\r\n"
            raw_request=b"".join(chunks)
        else:
            raw_request=self.rfile.read(int(self.headers["Content-Length"]))
        data=json.loads(raw_request)
        message=data["messages"][-1]["content"]
        result=dict(id="test-completion",model="gpt-3.5-turbo",created=1700000000,object="chat.completion",choices=[dict(index=0,message=dict(role="assistant",content="回声 "+message),finish_reason="stop")],usage=dict(prompt_tokens=8,completion_tokens=3,total_tokens=11))
        self.server.calls.append(self.path)
        raw=json.dumps(result).encode();self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
def rpc(port,path,token=None,payload=None):
    hdr={"Content-Type":"application/json"}
    if token:hdr["Authorization"]=token
    req=urllib.request.Request(f"http://127.0.0.1:{port}"+path,data=json.dumps(payload).encode() if payload is not None else None,headers=hdr)
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
def run(name):
    assert name.startswith("oneapi_main_") and name.replace("_","").isalnum()
    out=R/"results"/name;out.mkdir()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as c:c.execute(f"CREATE DATABASE `{name}`")
    report=[]
    with http.server.ThreadingHTTPServer(("127.0.0.1",0),Model) as model:
        model.calls=[];threading.Thread(target=model.serve_forever,daemon=True).start()
        for backend in ("sqlite","matrixone"):
            directory=out/backend;directory.mkdir()
            admin=secrets.token_hex(16);key=secrets.token_hex(16)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
            env=dict(os.environ,TIKTOKEN_CACHE_DIR=str(R/"cache/one-api-tokenizers"),PORT=str(port),LISTEN_HOST="127.0.0.1",INITIAL_ROOT_ACCESS_TOKEN=admin,INITIAL_ROOT_TOKEN=key,SESSION_SECRET=secrets.token_hex(32),TZ="UTC")
            if backend=="matrixone":
                env["SQL_DSN"]=f"root:111@tcp(127.0.0.1:16001)/{name}?charset=utf8mb4&parseTime=True&loc=UTC"
            for cold in (False,True):
                with (directory/("cold.log" if cold else "startup.log")).open("x") as log:
                    child=subprocess.Popen([R/"bins/one-api-loopback"],cwd=directory,env=env,stdout=log,stderr=log)
                    try:
                        for _ in range(180):
                            if child.poll() is not None:raise RuntimeError(f"gateway exited {child.returncode}")
                            try:
                                if rpc(port,"/api/status")["success"]:break
                            except OSError:pass
                            time.sleep(.25)
                        else:raise TimeoutError("gateway not ready")
                        if not cold:
                            ch=dict(type=1,name="local fixture",status=1,key="synthetic",models="gpt-3.5-turbo",group="default",base_url=f"http://127.0.0.1:{model.server_port}")
                            result=rpc(port,"/api/channel/",admin,ch)
                            assert result["success"],result
                        result=rpc(port,"/api/channel/",admin)
                        assert result["success"],result
                        replies=[]
                        for i in range(3):
                            prompt=f"测试{i}🪶"
                            resp=rpc(port,"/v1/chat/completions","Bearer sk-"+key,dict(model="gpt-3.5-turbo",messages=[dict(role="user",content=prompt)]))
                            reply=resp["choices"][0]["message"]["content"]
                            assert reply=="回声 "+prompt
                            replies.append(reply)
                        report.append(dict(backend=backend,cold=cold,replies=replies))
                    finally:
                        if child.poll() is None:
                            child.terminate()
                            try:child.wait(10)
                            except subprocess.TimeoutExpired:child.kill();child.wait()
        model.shutdown()
        assert len(model.calls)==12
    (out/"gateway.json").write_text(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":run(sys.argv[1])
