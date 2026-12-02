import asyncio
import json
import sys
from pathlib import Path

import pymysql
from sqlalchemy.ext.asyncio import create_async_engine

R=Path(__file__).resolve().parents[1]
def db(name):
    assert name.startswith("session_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as con,con.cursor() as c:
        c.execute(f"CREATE DATABASE `{name}`")

async def openai_sessions(engine):
    from agents.extensions.memory.sqlalchemy_session import SQLAlchemySession
    s=SQLAlchemySession("会话-🪶",engine=engine,create_tables=True)
    payload=[{"role":"user","content":f"语料 {i} 🪶\x00"} if i%2==0 else {"role":"assistant","content":f"response {i}"} for i in range(20)]
    await s.add_items(payload)
    assert await s.get_items()==payload
    assert await s.get_items(limit=3)==payload[-3:]
    assert await s.pop_item()==payload[-1]
    assert await s.get_items()==payload[:-1]
    return payload[:-1]

async def adk_sessions(engine):
    from google.adk.sessions import DatabaseSessionService
    from google.adk.events import Event,EventActions
    from google.genai import types
    svc=DatabaseSessionService(db_engine=engine)
    args=dict(app_name="demo_app",user_id="参与者",session_id="chat001")
    session=await svc.create_session(**args,state={"flag":False})
    for i in range(20):
        item=Event(id=f"evt{i:02}",invocation_id=f"inv{i}",author="agent",content=types.Content(role="model",parts=[types.Part(text=f"answer 🪶 {i}")]),actions=EventActions(state_delta={"index":i}),timestamp=1800000000.+i)
        await svc.append_event(session,item)
    loaded=await svc.get_session(**args)
    assert loaded.state=={"flag":False,"index":19} and len(loaded.events)==20
    records=[e.model_dump(mode="json",exclude_none=True) for e in loaded.events]
    assert [e["id"] for e in records]==[f"evt{i:02}" for i in range(20)]
    return records

async def run(kind,name):
    db(name)
    out=R/"results"/name
    out.mkdir()
    logs=[]
    case={"openai":openai_sessions,"adk":adk_sessions}[kind]
    for url in (f"sqlite+aiosqlite:///{out}/original.db",f"matrixone+asyncmy://root:111@127.0.0.1:16001/{name}"):
        engine=create_async_engine(url)
        try: value=await case(engine)
        finally: await engine.dispose()
        engine=create_async_engine(url)
        try:
            if kind=="openai":
                from agents.extensions.memory.sqlalchemy_session import SQLAlchemySession
                cold=SQLAlchemySession("会话-🪶",engine=engine)
                assert await cold.get_items()==value
                await cold.clear_session()
                assert await cold.get_items()==[]
            else:
                from google.adk.sessions import DatabaseSessionService
                cold=DatabaseSessionService(db_engine=engine)
                ses=await cold.get_session(app_name="demo_app",user_id="参与者",session_id="chat001")
                assert [e.model_dump(mode="json",exclude_none=True) for e in ses.events]==value
        finally:await engine.dispose()
        logs.append(value)
    assert logs[0]==logs[1]
    (out/"session-comparison.json").write_text(json.dumps(logs,ensure_ascii=False,indent=2))

if __name__=="__main__":asyncio.run(run(*sys.argv[1:]))
