"""Exercise application-owned business objects and reopen each storage client for reconciliation."""
import asyncio
import importlib
import os
import sys
from pathlib import Path

PROJECTS={"clawith","tracely","hermesagent","futureagi","maxkb","khoj"}

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    url="matrixone+pymysql://root:111@127.0.0.1:16001/"+name
    from payload_fixture import for_record
    def value(i):return for_record("合成条目 "+str(i)+" 🪶",i)
    if project=="clawith":
        from sqlalchemy.ext.asyncio import async_sessionmaker,create_async_engine
        target=url.replace("+pymysql","+asyncmy")
        sys.path.insert(0,str(root/"sources/clawith/backend"))
        os.environ["DATABASE_URL"]=target
        from app.database import bind_session_context
        from app.dao.system_setting_dao import SystemSettingDAO,SystemSetting
        eng=create_async_engine(target,pool_pre_ping=True)
        async with eng.begin() as conn:await conn.run_sync(SystemSetting.__table__.create)
        sessions=async_sessionmaker(eng,expire_on_commit=False)
        dao=SystemSettingDAO()
        async def access(kind,i):
            key="settings_"+str(i)
            async with sessions() as session,bind_session_context(session):
                if kind=="write":
                    await dao.create(obj_in={"key":key,"value":{"models":[value(i)]}})
                    await session.commit()
                else:assert await dao.get_value(key)=={"models":[value(i)]}
        await access("write",-1)
        async def op(kind,i):await access(kind,i if kind=="write" else -1)
        async def cold(ids):
            await eng.dispose()
            for first in range(0,len(ids),8):
                await asyncio.gather(*(access("read",i) for i in ids[first:first+8]))
            await eng.dispose()
        async def lookup(i):await access("read",i)
        op.read_record=lookup
        return op,cold
    if project=="tracely":
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from tracely.infrastructure.db import repositories as api
        from tracely.infrastructure.db.models import User,Organization,Project,AssistantChat
        db=create_engine(url)
        for model in (User,Organization,Project,AssistantChat):model.__table__.create(db)
        with Session(db) as s:
            s.add(Project(id="proj",slug="bench",name="local"));s.commit()
        def write(i):
            with Session(db) as s:
                api.assistant_chat_save(s,"proj",str(i),chat_id=None,messages=[{"role":"user","content":value(i)}],title="transcript")
        def read(i):
            with Session(db) as s:
                chats=api.assistant_chat_list(s,"proj",str(i))
                assert len(chats)==1
                c=api.assistant_chat_get(s,"proj",str(i),chats[0].id)
                assert c.messages==[{"role":"user","content":value(i)}] and c.title=="transcript"
        reopen=db.dispose
    elif project=="hermesagent":
        sys.path.insert(0,str(root/"sources/hermesagent"))
        os.environ.update(HERMES_HOME=str(out/"profile"),HERMES_GOAL_MATRIXONE_URL=url)
        (out/"profile").mkdir()
        from hermes_cli import goals
        from hermes_cli.matrixone_goals import goal_metadata
        def write(i):goals.save_goal(str(i),goals.GoalState(goal=value(i),max_turns=8,created_at=1))
        def read(i):
            g=goals.load_goal(str(i))
            assert g and (g.goal,g.max_turns,g.status)==(value(i),8,"active")
        def reopen():
            goals._goal_metadata().engine.dispose()
            goal_metadata.cache_clear()
    else:
        os.environ.update(APP_RECEIPT=str(out/"django-proof.json"),APP_MATRIXONE_URL=url.replace("matrixone+pymysql:","matrixone:"))
        case=importlib.import_module(project+"_case")
        if project=="futureagi":case.configure()
        from django.db import connections
        if project=="futureagi":
            from model_hub.metric_prompt_checks import PromptChecker as model,cached_metric_prompt,record_metric_prompt
            def write(i):record_metric_prompt(str(i),{"prompts":value(i),"is_ambiguity":False,"explanation":"confirmed"})
            def read(i):assert cached_metric_prompt(str(i))==value(i)
        elif project=="maxkb":
            model=case.ApplicationLongTermMemory
            def write(i):case.save_extracted_memory(case.a,str(i),value(i))
            def read(i):assert case.find_memory(case.a,str(i)).memory==value(i)
        elif project=="khoj":
            model=case.ProcessLock
            def write(i):case.Locks.set_process_lock("index_"+str(i),86400)
            def read(i):assert case.Locks.is_process_locked_by_name("index_"+str(i))
        else:raise ValueError(project)
        def create():
            with connections[model.objects.db].schema_editor() as editor:editor.create_model(model)
        await asyncio.to_thread(create)
        # Each request owns its connection (Django stores them on the worker thread).
        def public_call(fn,i):
            try:return fn(i)
            finally:connections.close_all()
        def reopen():pass
    if project in {"tracely","hermesagent"}:
        def public_call(fn,i):return fn(i)
    await asyncio.to_thread(public_call,write,-1)
    async def op(kind,i):
        await asyncio.to_thread(public_call,write if kind=="write" else read,i if kind=="write" else -1)
    async def cold(ids):
        await asyncio.to_thread(reopen)
        for first in range(0,len(ids),8):
            await asyncio.gather(*(asyncio.to_thread(public_call,read,i) for i in ids[first:first+8]))
        await asyncio.to_thread(reopen)
    async def lookup(i):await asyncio.to_thread(public_call,read,i)
    op.read_record=lookup
    return op,cold
