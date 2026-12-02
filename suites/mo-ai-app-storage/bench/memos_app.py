import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from memos import MOS, MOSConfig
from memos.configs.mem_user import UserManagerConfigFactory
from memos.mem_user.persistent_factory import PersistentUserManagerFactory
from testdb import create

ROOT = Path(__file__).resolve().parents[1]
def storage(name):
    return {"backend":"matrixone","config":{"host":"127.0.0.1","port":16001,"database":name,"password":os.environ.get("MEMOS_TEST_PASSWORD","111")}}

def manager(name):
    return PersistentUserManagerFactory.from_config(UserManagerConfigFactory(**storage(name)))

def config():
    return MOSConfig.model_validate_json((ROOT/"sources/memos/examples/data/config/simple_memos_config.json").read_text())

def forbid_sqlite(event, args):
    if event == "sqlite3.connect":
        raise AssertionError("unexpected SQLite connection")

def run(name, cold):
    received = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path,body))
            data=json.dumps({"id":"local","object":"chat.completion","created":1,"model":"local","choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":"local reply Ω"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-type","application/json")
            self.send_header("Content-length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    if not cold: create(name)
    with ThreadingHTTPServer(("127.0.0.1",0), Handler) as server:
        Thread(target=server.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{server.server_port}/v1"
        llm={"backend":"openai","config":{"api_key":"local","api_base":url,"model_name_or_path":"local"}}
        reader={"llm":llm,"embedder":{"backend":"universal_api","config":{"api_key":"local","base_url":url,"provider":"openai","model_name_or_path":"local"}},"chunker":{"backend":"markdown","config":{}}}
        model=MOSConfig(chat_model=llm,mem_reader={"backend":"simple_struct","config":reader},user_manager=storage(name))
        sys.addaudithook(forbid_sqlite)
        app=MOS(model)
        if not cold:
            assert app.create_user(user_name="参与者🧭",user_id="participant")=="participant"
            assert app.create_cube_for_user("语料","participant","/path/🪶","docs")=="docs"
            assert app.user_manager.save_user_config("participant",config())
        users=app.list_users()
        assert any(x["user_id"]=="participant" and x["user_name"]=="参与者🧭" and x["role"]=="USER" for x in users)
        assert app.user_manager.get_user_config("participant").user_id=="root"
        assert app.user_manager.get_cube("docs").owner_id=="participant"
        assert app.chat("local test prompt",user_id="participant")=="local reply Ω"
        assert len(received)==1 and received[0][0]=="/v1/chat/completions"
        app.user_manager.close()
        server.shutdown()
    print(json.dumps(dict(database=name,cold=cold,users=users,requests=len(received),result="passed"),ensure_ascii=False))

if __name__=="__main__":
    run(sys.argv[1],len(sys.argv)>2)
