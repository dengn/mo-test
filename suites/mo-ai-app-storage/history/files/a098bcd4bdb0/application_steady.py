"""Shared workflows using project-provided conversation, caching and execution interfaces."""
import asyncio
import importlib.util
import os
import sys
from pathlib import Path
from uuid import UUID

PROJECTS={"mem0","dspy","weave","deepeval","crewai","zenml","xagent","raggenie","langbot","langflow","superagentx","hayhooks","quivr","toolkit","cognee"}

def load_module(label,path):
    spec=importlib.util.spec_from_file_location(label,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[label]=module
    spec.loader.exec_module(module)
    return module

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    url="matrixone+pymysql://root:111@127.0.0.1:16001/"+name
    async_url=url.replace("+pymysql","+asyncmy")
    mysql=url.replace("matrixone+pymysql:","mysql:")
    def key(i):return "item-"+str(i)
    def content(i):return "记录 "+str(i)+" 🪶"
    def thread(fn):
        async def run(*args):return await asyncio.to_thread(fn,*args)
        return run
    def reset():pass
    def finish():pass
    if project=="mem0":
        os.environ.update(MEM0_TELEMETRY="false",MEM0_DIR=str(out/"mem0"))
        from mem0.memory.storage import create_history_manager
        client=create_history_manager(url)
        def put(i):client.save_messages([{"role":"user","name":"evaluator","content":content(i)}],key(i))
        def get(i):
            got=client.get_last_messages(key(i))
            assert [(r["name"],r["role"],r["content"]) for r in got]==[("evaluator","user",content(i))]
        def reset():
            nonlocal client
            client.close();client=create_history_manager(url)
    elif project=="dspy":
        os.environ["DSPY_CACHEDIR"]=str(out/"cache-init")
        from dspy.clients.cache import Cache
        def opened():return Cache(enable_memory_cache=False,enable_disk_cache=True,disk_cache_dir=str(out/"cache"),matrixone_url=url)
        client=opened()
        def request(i):return {"model":"local","prompt":key(i)}
        def put(i):client.put(request(i),{"text":content(i)},[])
        def get(i):assert client.get(request(i),[])=={"text":content(i)}
        def reset():
            nonlocal client
            client.disk_cache.close();client=opened()
    elif project=="weave":
        os.environ.update(WANDB_MODE="offline",WEAVE_DISABLED="true",WEAVE_MATRIXONE_TRACE_CACHE_URL=url)
        from weave.trace_server_bindings.caching_middleware_trace_server import create_memory_disk_cache
        def opened():return create_memory_disk_cache(str(out/"cache"),size_limit=1024*1024*1024,memory_size=1)
        client=opened()
        def put(i):client.put(key(i),content(i))
        def get(i):
            # Exceed the one-entry memory cache before validating the durable value.
            client.get("separate-cache-key")
            assert client.get(key(i))==content(i)
        def reset():
            nonlocal client
            client.close();client=opened()
    elif project=="deepeval":
        os.environ.update(DEEPEVAL_TELEMETRY_OPT_OUT="YES",DEEPEVAL_DISABLE_DOTENV="1")
        from deepeval.sqlite_store import store
        fixture=load_module("eval_archive_fixture",root/"sources/deepeval/tests/test_core/test_sqlite_store.py")
        target=url.replace("+pymysql","")
        ids={}
        def put(i):
            run=fixture._make_test_run(identifier=key(i))
            ids[i]=store.write_test_run(run,target,include_row_json=True)
        def get(i):
            index,data=store.load_test_run_payload(target,ids[i])
            assert index==ids[i] and data["identifier"]==key(i) and data["testCases"] and data["conversationalTestCases"]
    elif project=="crewai":
        os.environ.update(CREWAI_DISABLE_TELEMETRY="true",OTEL_SDK_DISABLED="true",XDG_DATA_HOME=str(out/"data"))
        from crewai.flow.persistence.matrixone import MatrixOneFlowPersistence
        client=MatrixOneFlowPersistence(url)
        def put(i):client.save_state(key(i),"summary",{"id":key(i),"message":content(i),"count":1})
        def get(i):assert client.load_state(key(i))=={"id":key(i),"message":content(i),"count":1}
        def reset():
            nonlocal client
            client._engine.dispose();client=MatrixOneFlowPersistence(url)
    elif project=="zenml":
        os.environ.update(ZENML_CONFIG_PATH=str(out/"zenml"),ZENML_ANALYTICS_OPT_IN="false")
        from zenml.zen_stores.sql_zen_store import SqlZenStore,SqlZenStoreConfiguration
        from zenml.models import TagRequest
        from zenml.enums import ColorVariants
        def opened():return SqlZenStore(config=SqlZenStoreConfiguration(url=mysql),skip_default_registrations=False)
        client=opened();ids={}
        def put(i):ids[i]=client.create_tag(TagRequest(name=key(i),color=list(ColorVariants)[0],exclusive=bool(i%2))).id
        def get(i):
            got=client.get_tag(ids[i]);assert got.name==key(i) and got.exclusive==bool(i%2)
        def reset():
            nonlocal client
            client.engine.dispose();client=opened()
    elif project=="xagent":
        sys.path.insert(0,str(root/"sources/xagent"));os.environ["MYSQL_DB_URL"]=url
        from XAgentServer.database.interface.recorder import RecordDBInterface as api
        from XAgentServer.database.models import RunningRecord
        from XAgentServer.models.recorder import XAgentRunningRecord
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        db=create_engine(url);RunningRecord.__table__.create(db)
        def put(i):
            with Session(db) as s:api.insert_record(s,XAgentRunningRecord(record_id=key(i),current="1",node_id="summary",node_type="gen",data={"answer":content(i)},create_time="2026-01-01T00:00:01",update_time="2026-01-01T00:00:01",is_deleted=False))
        def get(i):
            with Session(db) as s:assert [(r.node_id,r.data) for r in api.get_record_list(s,key(i))]==[("summary",{"answer":content(i)})]
        reset=db.dispose
    elif project=="raggenie":
        sys.path.insert(0,str(root/"sources/raggenie"));os.environ["DATABASE_URL"]=url
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from app.models import connector,provider,environment,llmchat,user
        from app.utils.database import Base
        from app.services import llmchat as api
        from app.schemas import llmchat as dto
        db=create_engine(url);Base.metadata.create_all(db.execution_options(isolation_level="AUTOCOMMIT"))
        with Session(db) as s:
            en=environment.Environment(name="evaluation");s.add(en);s.flush()
            cfg=connector.Configuration(name="QA",short_description="chat",environment_id=en.id);s.add(cfg);s.commit();cid,eid=cfg.id,en.id
        def put(i):
            with Session(db) as s:
                row,error=api.create_chat(dto.ChatHistoryCreate(chat_context_id=key(i),chat_query=key(i),chat_answer={"text":content(i)},chat_summary="摘要",configuration_id=cid,environment_id=eid,user_id=12),s)
                assert not error and row.primary_chat
        def get(i):
            with Session(db) as s:
                rows,error=api.list_all_chats_by_context_id(key(i),s);assert not error and [r.chat_answer for r in rows]==[{"text":content(i)}]
        reset=db.dispose
    elif project=="quivr":
        sys.path.insert(0,str(root/"sources/quivr/scripts/eval"))
        from search_campaign import open_study,objectives,suggest
        spec={"policy":{"baseline":{}},"space":{"candidate_count":{"choices":[20,40,60]}}}
        def setup():
            cm=open_study("retrieval",url,seed=17);return cm,cm.__enter__()
        cm,study=setup(); ids={};recovered=None
        def put(i):
            trial=study.ask()
            depth=suggest(trial,spec)["candidate_count"]
            trial.set_user_attr("sample",content(i))
            values=objectives({"aggregate_sets":{"synthetic":{"candidate":{"ndcg_at_10":0.8,"cost_per_search_usd":0.01,"latency_p95_ms":12}}}},{"synthetic":1})
            study.tell(trial,values);ids[i]=(trial.number,depth,values)
        def get(i):
            number,depth,values=ids[i]
            trial=(recovered if recovered is not None else {t.number:t for t in study.get_trials(deepcopy=False)})[number]
            assert trial.params["candidate_count"]==depth and trial.user_attrs["sample"]==content(i) and list(trial.values)==list(values)
        def finish():cm.__exit__(None,None,None)
        def reset():
            nonlocal cm,study,recovered
            cm.__exit__(None,None,None);cm,study=setup();recovered={t.number:t for t in study.get_trials(deepcopy=False)}
    elif project=="langbot":
        from sqlalchemy.ext.asyncio import create_async_engine
        from langbot.pkg.agent.runner.persistent_state_store import PersistentStateStore
        from langbot.pkg.entity.persistence.runner_state import RunnerState
        db=create_async_engine(async_url)
        async with db.begin() as conn:await conn.run_sync(RunnerState.__table__.create)
        client=PersistentStateStore(db)
        async def put(i):assert await client.state_set("binding",key(i),[content(i),i],"runner","binding","conversation")==(True,None)
        async def get(i):assert await client.state_get("binding",key(i))==[content(i),i]
        reset=db.dispose
    elif project=="langflow":
        os.environ.update(LANGFLOW_DATABASE_URL=async_url,LANGFLOW_DO_NOT_TRACK="true",LANGFLOW_CONFIG_DIR=str(out/"config"))
        from langflow.memory import aadd_messages,aget_messages
        from langflow.schema.message import Message
        from langflow.services.database.models.message.model import MessageTable
        from langflow.services.database.service import DatabaseService
        from lfx.services.settings.base import Settings
        from lfx.services.settings.auth import AuthSettings
        from lfx.services.settings.service import SettingsService
        from lfx.services.manager import get_service_manager
        from lfx.services.schema import ServiceType
        def opened():
            db=DatabaseService(SettingsService(Settings(database_url=async_url,config_dir=str(out/"config")),AuthSettings()))
            get_service_manager().services[ServiceType.DATABASE_SERVICE]=db;return db
        client=opened()
        async with client.engine.begin() as conn:await conn.run_sync(MessageTable.__table__.create)
        async def put(i):await aadd_messages(await Message.create(text=content(i),sender="User",sender_name="guest",session_id=key(i)),flow_id=UUID(int=10),user_id=UUID(int=5))
        async def get(i):assert [m.text for m in await aget_messages(session_id=key(i),flow_id=UUID(int=10),user_id=UUID(int=5))]==[content(i)]
        async def reset():
            nonlocal client
            await client.engine.dispose();client=opened()
    elif project=="superagentx":
        from superagentx.db_store.db_storage import SQLBaseStorage
        client=SQLBaseStorage(async_url);await client.setup()
        async def put(i):
            await client.create_pipe(key(i),conversation_id=key(i),input_query=content(i))
            await client.mark_agent_completed(key(i),"agent","runner",content(i),"Completed")
            await client.update_pipe_status(key(i),"Completed")
        async def get(i):assert await client.pipe_exists(key(i)) and await client.is_agent_processed(key(i),"agent","runner")
        async def reset():
            nonlocal client
            await client.close();client=SQLBaseStorage(async_url)
    elif project=="hayhooks":
        sys.path.insert(0,str(root/"sources/hayhooks/src"))
        from hayhooks.durable.engine import initial_control,PayloadKind
        from hayhooks.durable.matrixone import MatrixOneExecutionStore
        def opened():return MatrixOneExecutionStore(url.replace("+pymysql",""),"pipeline")
        client=opened();await client.initialize()
        async def put(i):
            ctrl=initial_control(run_id=key(i),idempotency_digest=key(i),idempotency_binding_digest=key(i),deployment=client.deployment,definition_revision="v1",owner_id="owner",kind="pipeline",now_ms=0)
            assert (await client.submit(ctrl,content(i).encode())).created
        async def get(i):
            run=await client.read(key(i));assert run.control.run_id==key(i) and run.payloads[PayloadKind.INPUT].decode()==content(i)
        async def reset():
            nonlocal client
            client=opened();await client.initialize()
    elif project=="toolkit":
        source=root/"sources/agent-service-toolkit/src";sys.path.insert(0,str(source))
        os.environ.update(USE_FAKE_MODEL="true",LANGCHAIN_TRACING_V2="false")
        from core.settings import settings,DatabaseType
        from pydantic import SecretStr
        from memory import initialize_database
        from langchain_core.messages import HumanMessage
        agent=load_module("command_agent",source/"agents/command_agent.py").command_agent
        settings.DATABASE_TYPE=DatabaseType.MATRIXONE;settings.MATRIXONE_URL=SecretStr(mysql)
        manager=initialize_database();saver=await manager.__aenter__();await saver.setup();agent.checkpointer=saver
        def cfg(i):return {"configurable":{"thread_id":key(i)}}
        async def put(i):
            result=await agent.ainvoke({"messages":[HumanMessage(content=content(i))]},cfg(i))
            assert len(result["messages"])==3
        async def get(i):
            saved=await agent.aget_state(cfg(i));messages=saved.values["messages"]
            assert len(messages)==3 and messages[0].content==content(i) and messages[1].content in ("Hello a","Hello b")
        async def reset():
            nonlocal manager
            await manager.__aexit__(None,None,None);manager=initialize_database();agent.checkpointer=await manager.__aenter__()
    elif project=="cognee":
        os.environ.update(DB_PROVIDER="matrixone",DB_NAME=name,DB_PATH=str(out),DB_HOST="127.0.0.1",DB_PORT="16001",DB_USERNAME="root",DB_PASSWORD="111",TELEMETRY_DISABLED="true",SYSTEM_ROOT_DIRECTORY=str(out/"system"),DATA_ROOT_DIRECTORY=str(out/"data"))
        from cognee.infrastructure.databases.relational import get_relational_engine
        from cognee.infrastructure.databases.relational.config import get_relational_config
        from cognee.modules.data.methods.create_dataset import create_dataset
        from cognee.modules.data.methods.get_dataset import get_dataset
        from cognee.modules.data.models import Dataset,Data
        from cognee.modules.users.models import User
        get_relational_config.cache_clear();db=get_relational_engine()
        async with db.engine.begin() as conn:
            for model in (Dataset,Data):await conn.run_sync(model.__table__.create)
        u=User(id=UUID(int=1),tenant_id=None,email="unit@example.invalid");ids={}
        async def put(i):ids[i]=(await create_dataset(key(i),u)).id
        async def get(i):
            row=await get_dataset(u.id,ids[i]);assert row and row.name==key(i) and row.owner_id==u.id
        reset=db.engine.dispose
    else:raise ValueError(project)
    if project in {"mem0","dspy","weave","deepeval","crewai","zenml","xagent","raggenie","quivr"}:
        put,get,reset=thread(put),thread(get),thread(reset)
    await put(-1)
    async def op(kind,i):
        if kind=="write":await put(i)
        else:await get(-1)
    async def cold(ids):
        await reset();await get(-1)
        for first in range(0,len(ids),8):
            await asyncio.gather(*(get(i) for i in ids[first:first+8]))
        await asyncio.to_thread(finish)
    return op,cold
