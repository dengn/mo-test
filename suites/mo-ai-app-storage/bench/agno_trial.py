import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pymysql
from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.db.mysql import MySQLDb
from agno.db.sqlite import SqliteDb
from agno.db.base import SessionType

ROOT=Path(__file__).resolve().parents[1]
class Replies(BaseHTTPRequestHandler):
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt=next(m["content"] for m in reversed(data["messages"]) if m["role"]=="user")
        resp={"model":"local","object":"chat.completion","id":"answer","created":100,"choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":"收到 "+prompt}}],"usage":{"prompt_tokens":5,"completion_tokens":2,"total_tokens":7}}
        body=json.dumps(resp).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
def run(name):
    assert name.startswith("agno_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as con,con.cursor() as c:c.execute(f"CREATE DATABASE `{name}`")
    out=ROOT/"results"/name;out.mkdir()
    def sql():return SqliteDb(db_file=str(out/"original.db"))
    def native():return MySQLDb(db_url=f"matrixone+pymysql://root:111@127.0.0.1:16001/{name}",db_schema=name)
    results=[]
    with ThreadingHTTPServer(("127.0.0.1",0),Replies) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        model=OpenAIChat(id="local",api_key="local",base_url=f"http://127.0.0.1:{srv.server_port}/v1")
        for make in (sql,native):
            db=make()
            agent=Agent(model=model,db=db,id="bench-agent",session_id="s03",user_id="owner",telemetry=False)
            responses=[]
            for prompt in ("第一句","第二句🪶"):
                ans=agent.run(prompt)
                assert ans.content=="收到 "+prompt,ans.content
                responses.append(ans.content)
            fresh=make()
            ses=fresh.get_session("s03",SessionType.AGENT)
            assert ses and len(ses.runs)==2 and ses.user_id=="owner"
            assert [r.content for r in ses.runs]==responses
            results.append(responses)
        srv.shutdown()
    assert results[0]==results[1]
    (out/"compared.json").write_text(json.dumps(results,ensure_ascii=False))
if __name__=="__main__":run(sys.argv[1])
