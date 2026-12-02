"""Retained workloads on audited project-specific repositories."""
import asyncio
import datetime
import json
import os
from pathlib import Path
import sys
from uuid import UUID
from payload_fixture import for_record

PROJECTS={"kag","llmgraphbuilder","everos","aichat","maibot","deeptutor","evidently","opensre"}

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    native="mysql+pymysql://root:111@127.0.0.1:16001/"+name
    plugin=native.replace("mysql+","matrixone+")
    def thread(fn):
        async def call(*args):
            return await asyncio.to_thread(fn,*args)
        return call
    if project=="deeptutor":
        sys.path.insert(0,str(root/"sources/deeptutor"))
        from deeptutor.services.session.sqlite_store import SQLiteSessionStore
        os.environ["DEEPTUTOR_REWARD_MATRIXONE_URL"]=plugin
        store=SQLiteSessionStore(out/"ancillary.sqlite")
        async def put(i):
            result=await store.upsert_reading_quiz_reward("book"+str(i),1,5)
            assert result["stars"]==5
        async def get(i):
            records=await store.list_reading_quiz_rewards("book"+str(i))
            assert [(r["locator"],r["stars"]) for r in records]==[(1,5)]
        async def reopen():
            nonlocal store
            store._matrixone_rewards.engine.dispose()
            store=SQLiteSessionStore(out/"ancillary.sqlite")
    elif project=="everos":
        sys.path.insert(0,str(root/"sources/everos/src"))
        from everos.config import SqliteSettings
        from everos.infra.persistence.memory_root import MemoryRoot
        from everos.infra.persistence.sqlite.sqlite_manager import SqliteDatabase
        from everos.infra.persistence.sqlite.repositories import SqliteRepos
        from everos.infra.persistence.sqlite.stores import SqliteReflectionReportStore
        from everos.memory.models import ReflectionReport
        os.environ["EVEROS_REFLECTION_MATRIXONE_URL"]=native.replace("+pymysql","+asyncmy")
        def new():
            db=SqliteDatabase(MemoryRoot(out/"root"),SqliteSettings())
            repo=SqliteRepos.over(db).reflection_report
            return db,repo,SqliteReflectionReportStore(repo)
        db,repo,store=new()
        await db.create_schema()
        async def put(i):
            await store.create(ReflectionReport(id=str(i),cluster_id="c"+str(i),owner_id="u",app_id="a",project_id="p",mode="init",source_members=[(for_record("合成-"+str(i),i),"episode")],merged_entry_id="output"+str(i),deprecated_fact_count=0))
        async def get(i):
            row=await repo.get_latest_for_cluster("c"+str(i))
            assert row and row.id==str(i) and row.source_count==1 and row.merged_entry_id=="output"+str(i)
            assert json.loads(row.source_members)==[{"member_id":for_record("合成-"+str(i),i),"member_type":"episode"}]
        async def reopen():
            nonlocal db,repo,store
            await db.dispose()
            db,repo,store=new()
    elif project=="evidently":
        sys.path.insert(0, str(root / "sources/evidently/src"))
        import threading
        from sqlalchemy import create_engine,event
        from component_trial import dump
        from evidently.core.metric_types import MetricConfig,SingleValue
        from evidently.core.serialization import ReportModel,SnapshotModel
        from evidently.ui.service.base import Project,SeriesFilter,User
        from evidently.ui.service.storage.sql.data import SQLDataStorage
        from evidently.ui.service.storage.sql.metadata import SQLProjectMetadataStorage
        from evidently.ui.service.storage.sql.models import Base
        pool_counts={}
        def new(stage):
            engine=create_engine(plugin)
            counts={"active":0,"peak":0,"threads":set(),"connections":set()}
            pool_counts[stage]=counts
            lock=threading.Lock()
            @event.listens_for(engine,"checkout")
            def checkout(connection,record,proxy):
                with lock:
                    counts["active"]+=1
                    counts["peak"]=max(counts["peak"],counts["active"])
                    counts["threads"].add(threading.get_ident())
                    counts["connections"].add(connection.thread_id())
            @event.listens_for(engine,"checkin")
            def checkin(connection,record):
                with lock:counts["active"]-=1
            return engine,SQLProjectMetadataStorage(engine),SQLDataStorage(engine)
        engine,store,metrics=new("warm")
        Base.create_all(engine)
        user=User(id=UUID(int=100),name="本地作者")
        created_at=datetime.datetime(2026,1,1)
        dump(out/"client-config.json",dict(warm_processes=1,cold_processes=1,
            model="independent request threads running the original synchronous-SQL application coroutine",
            orm_pool_size=engine.pool.size(),orm_max_overflow=engine.pool._max_overflow))
        snapshot_ids={}
        metric_filter=[SeriesFilter(metric="validation_score",metric_labels={"column":"prediction"},
                                    tags=["holdout"],metadata={"source":"local"})]
        def score(i):return ((i+2)%101)/128
        async def store_monitoring_run(i):
            key=UUID(int=i+2)
            project_row=Project(id=key,name=f"监控 {i}",description=for_record(f"描述 {i}",i),created_at=created_at)
            assert (await store.add_project(project_row,user)).id==key
            metric=SingleValue(value=score(i),display_name="Validation score")
            metric.set_metric_location(MetricConfig(metric_id="score",params={"type":"validation_score","column":"prediction"}))
            report=SnapshotModel(report=ReportModel(items=[]),name=f"evaluation {i}",timestamp=created_at,
                                 metadata={"source":"local"},tags=["holdout"],metric_results={"score":metric},
                                 top_level_metrics=[],widgets=[],tests_widgets=[])
            snapshot_id=await store.add_snapshot(key,report)
            await metrics.add_snapshot_points(key,snapshot_id,report)
            snapshot_ids[i]=str(snapshot_id)
        async def read_monitoring_run(i):
            key=UUID(int=i+2)
            row=await store.get_project(key)
            assert (row.id,row.name,row.description,row.created_at,row.version)==(key,f"监控 {i}",for_record(f"描述 {i}",i),created_at,"1")
            result=await metrics.get_data_series(key,metric_filter,created_at,created_at)
            series,=result.series
            source,=result.sources
            assert series.values==[score(i)] and str(source.snapshot_id)==snapshot_ids[i]
            assert source.tags==["holdout"] and source.metadata=={"source":"local"} and source.timestamp==created_at
        async def put(i):await asyncio.to_thread(asyncio.run,store_monitoring_run(i))
        async def get(i):await asyncio.to_thread(asyncio.run,read_monitoring_run(i))
        async def reopen():
            nonlocal engine,store,metrics
            engine.dispose()
            dump(out/"monitoring-snapshot-ids.json",snapshot_ids)
            engine,store,metrics=new("cold")
        def record_pools():
            evidence={stage:dict(peak_checked_out=c["peak"],worker_threads=len(c["threads"]),physical_connections=len(c["connections"]),
                       session_ids=sorted(c["connections"])) for stage,c in pool_counts.items()}
            assert all(c["active"]==0 for c in pool_counts.values())
            assert pool_counts["cold"]["connections"] and pool_counts["warm"]["connections"].isdisjoint(pool_counts["cold"]["connections"])
            dump(out/"evidently-orm-concurrency.json",evidence)
            engine.dispose()
    else:
        if project=="kag":
            os.environ["KAG_CHECKPOINT_MATRIXONE_URL"]=native
            sys.path.insert(0,str(root/"sources/kag"))
            from kag.common.checkpointer import CheckpointerManager as Manager
            cfg={"type":"matrixone","ckpt_dir":str(out/"checkpoint")}
            store=Manager.get_checkpointer(cfg)
            def insert(i):store.write_to_ckpt(str(i),{"seq":i,"key":for_record("检查点",i)})
            def fetch(i):assert store.read_from_ckpt(str(i))=={"seq":i,"key":for_record("检查点",i)}
            def reset():
                nonlocal store
                Manager.close();store=Manager.get_checkpointer(cfg)
        elif project=="llmgraphbuilder":
            os.environ["GRAPH_BUILDER_MATRIXONE_HISTORY_URL"]=native
            sys.path.insert(0,str(root/"sources/llmgraphbuilder/backend"))
            from src.chat_history import create_neo4j_chat_message_history,get_user_session_id
            from src.matrixone_chat_history import history_engine
            def history(i):
                email=f"user-{i}@local.invalid"
                return create_neo4j_chat_message_history(None,get_user_session_id(email,"local"),email,"local")
            def insert(i):history(i).add_user_message(for_record(f"消息 {i}",i))
            def fetch(i):
                rows=history(i).messages
                assert [(m.type,m.content) for m in rows]==[("human",for_record(f"消息 {i}",i))]
            def reset():history_engine(native).dispose();history_engine.cache_clear()
        elif project=="maibot":
            os.environ["MAIBOT_MATRIXONE_REGISTRY_URL"]=plugin
            sys.path.insert(0,str(root/"sources/maibot"))
            from src.host.registry import Registry
            folder=out/"host";folder.mkdir()
            store=Registry(folder);store.create()
            def ident(i):return f"{i+2:032x}"
            def insert(i):store.add_bot("助理"+str(i),folder/"bots"/str(i),owned=True,initialization="initialized",bot_id=ident(i))
            def fetch(i):
                bot=store.get_bot(ident(i))
                assert bot.name=="助理"+str(i) and bot.initialization=="initialized"
            def reset():
                nonlocal store
                store.remote.engine.dispose();store=Registry(folder)
        elif project=="aichat":
            os.environ["ACF_DATA_DIR"]=str(out/"private")
            from acf import config,db,projects
            config.settings.db_url=plugin
            db.init_db()
            with db.session_scope() as session:
                user=db.User(email="local@example.invalid",name="fixture",password_hash="fixture");session.add(user);session.flush();uid=user.id
            ids={}
            def insert(i):
                with db.session_scope() as session:
                    p=projects.create(session,uid,{"name":f"任务{i}","instructions":for_record(f"指令 {i} 🪶",i)})
                    session.flush();key=p.id
                ids[i]=key
            def fetch(i):
                with db.session_scope() as session:
                    p=projects.own(session,uid,ids[i])
                    assert (p.name,p.instructions)==(f"任务{i}",for_record(f"指令 {i} 🪶",i))
            def reset():
                (out/"project-ids.json").write_text(json.dumps(ids))
                db.init_db()
        elif project=="opensre":
            import types
            path=root/"sources/opensre";sys.path.insert(0,str(path))
            key="gateway.core.storage"
            if key not in sys.modules:
                mod=types.ModuleType(key);mod.__path__=[str(path/"gateway/core/storage")];sys.modules[key]=mod
            from gateway.core.storage.events.repository import handled_slack_event_repository
            os.environ["OPENSRE_MATRIXONE_HANDLED_EVENTS_URL"]=native.replace("mysql+pymysql","matrixone")
            store=handled_slack_event_repository(None)
            def insert(i):
                key=f"event-{i}"
                assert store.claim(key) and store.confirm(key)
            def fetch(i):assert store.claim(f"event-{i}") is False
            def reset():
                nonlocal store
                store=handled_slack_event_repository(None)
        else:raise ValueError(project)
        put,get,reopen=thread(insert),thread(fetch),thread(reset)
    await put(-1)
    async def op(kind,i):
        if kind=="write":await put(i)
        else:await get(-1)
    async def cold(ids):
        await reopen()
        await get(-1)
        for start in range(0,len(ids),8):
            group=ids[start:start+8]
            await asyncio.gather(*(get(i) for i in group))
            checked=start+len(group)
            if checked%1024==0 or checked==len(ids):
                receipt=out/"cold-progress.json"
                temporary=receipt.with_suffix(".part")
                temporary.write_text(json.dumps(dict(checked=checked,expected=len(ids))))
                temporary.replace(receipt)
        if project=="evidently":record_pools()
    op.read_record=get
    return op,cold
