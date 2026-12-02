"""Business operations on shared native application databases for pressure and retained capacity tests."""
import asyncio
import json
import os
import sys
import types
from pathlib import Path
from payload_fixture import for_record

PROJECTS={"honcho","holmesgpt","dbgpt","serviette","mindshub"}
async def build(project, name, out):
    root=Path(__file__).resolve().parents[1]
    endpoint="matrixone+asyncmy://root:111@127.0.0.1:16001/"+name
    pymysql_url=endpoint.replace("matrixone+asyncmy","mysql+pymysql")
    if project=="honcho":
        sys.path.insert(0,str(root/"sources/honcho"))
        from src.config import settings
        from src.vector_store import VectorRecord, get_external_vector_store
        settings.VECTOR_STORE.TYPE="matrixone"
        settings.VECTOR_STORE.DIMENSIONS=3
        settings.VECTOR_STORE.MATRIXONE_URL=endpoint
        repo=get_external_vector_store()
        async def put(i):
            await repo.upsert_many("facts",[VectorRecord(id=str(i),embedding=[1.,0.,0.],metadata={"key":str(i),"note":for_record(f"证据{i}",i)})])
        async def get(i):
            hits=await repo.query("facts",[1.,0.,0.],top_k=1,filters={"key":str(i)},include_attributes=["note"])
            assert len(hits)==1 and hits[0].id==str(i) and hits[0].metadata=={"note":for_record(f"证据{i}",i)} and abs(hits[0].score)<1e-6
        async def reopen():
            nonlocal repo
            await repo.close()
            get_external_vector_store.cache_clear()
            repo=get_external_vector_store()
    elif project=="serviette":
        sys.path.insert(0,str(root/"sources/serviette"))
        from serviette.config.schema import load_config_dict
        from serviette.server.accessors import build_accessor
        dimensions=32
        cfg=load_config_dict({"vector_db":dict(type="matrixone",connection_string=pymysql_url,embedding_dimension=dimensions,hybrid=True)}).vector_db
        repo=build_accessor(cfg)
        repo.prepare()
        def vector(i):
            # An odd multiplier permutes 32-bit keys. Each record has one exact cosine match.
            bits=((i+2)*2654435761)&0xffffffff
            return [1.0 if bits & (1<<position) else -1.0 for position in range(dimensions)]
        def chunk(i):
            return for_record(f"条目{i}",i)
        async def put(i):
            await asyncio.to_thread(repo.apply_change,dict(chunk_id=str(i),text=chunk(i),
                    metadata={"path":f"文档{i}","seen_at":42},embedding=vector(i)),True)
        async def get(i):
            rows=await repo.document_chunks(f"文档{i}",with_embeddings=True)
            assert rows==[dict(text=chunk(i),metadata={"path":f"文档{i}","seen_at":42},embedding=vector(i))]
        async def nearest(i):
            hit,=await repo.retrieve(vector(i),1)
            assert hit["text"]==chunk(i) and hit["metadata"]["path"]==f"文档{i}" and abs(hit["score"]-1.0)<1e-5
        async def reopen():
            nonlocal repo
            await repo.close()
            repo=build_accessor(cfg)
    else:
        if project=="dbgpt":
            for lib in ("dbgpt-core","dbgpt-ext"):
                sys.path.insert(0,str(root/"sources/dbgpt/packages"/lib/"src"))
            from dbgpt.storage.chat_history import ChatHistoryDao,ChatHistoryEntity,ChatHistoryMessageEntity
            from dbgpt.storage.metadata import DatabaseManager
            from dbgpt_ext.datasource.rdbms.conn_matrixone import MatrixOneParameters
            uri=MatrixOneParameters(host="127.0.0.1",port=16001,user="root",password="111",database=name).db_url(charset="utf8mb4")
            def new():
                manager=DatabaseManager()
                manager.init_db(uri)
                return manager,ChatHistoryDao(manager)
            db,repo=new()
            for model in (ChatHistoryEntity,ChatHistoryMessageEntity):model.__table__.create(db.engine)
            def insert(i):
                assert repo.raw_update(ChatHistoryEntity(conv_uid=f"c{i}",chat_mode="chat_normal",summary=for_record(f"项目{i}",i),user_name="local",sys_code="s",messages=json.dumps([i])))
            def fetch(i):
                row=repo.get_by_uid(f"c{i}")
                assert row.summary==for_record(f"项目{i}",i) and json.loads(row.messages)==[i]
            def reset():
                nonlocal db,repo
                db.engine.dispose()
                db,repo=new()
        elif project=="holmesgpt":
            sys.path.insert(0,str(root/"sources/holmesgpt"))
            parent="holmes.plugins.toolsets"
            pkg=types.ModuleType(parent)
            pkg.__path__=[str(root/"sources/holmesgpt/holmes/plugins/toolsets")]
            sys.modules[parent]=pkg
            from holmes.plugins.toolsets.mcp import oauth_token_store as stores
            stores.get_signing_key=lambda:"local-fixture-only-not-a-credential"
            def new():return stores.DalTokenStore.from_matrixone(pymysql_url.replace("mysql+pymysql","matrixone"),"bench")
            repo=new()
            def insert(i):assert repo.store_token("provider",{"access_token":f"fixture-{i}"},f"user-{i}")
            def fetch(i):assert repo.get_token("provider",f"user-{i}")=={"access_token":f"fixture-{i}"}
            def reset():
                nonlocal repo
                repo=new()
        else:
            sub=root/"sources/mindshub/backend/core_agent"
            sys.path.insert(0,str(sub))
            name_="anton.core.dispatch"
            package=types.ModuleType(name_)
            package.__path__=[str(sub/"anton/core/dispatch")]
            sys.modules[name_]=package
            from anton.core.dispatch import session_store
            os.environ["ANTON_MATRIXONE_SESSION_URL"]=pymysql_url
            def insert(i):
                repo=session_store.open_store(out/"sessions"/f"s{i}")
                try:repo.append("in","chat",{"message":for_record(f"消息{i}",i)})
                finally:repo.close()
            def fetch(i):
                repo=session_store.open_store(out/"sessions"/f"s{i}")
                try:
                    records=repo.read_undelivered("in")
                    assert len(records)==1 and records[0].content=={"message":for_record(f"消息{i}",i)}
                finally:repo.close()
            def reset():
                pass  # Each public store scope already opens and closes its own connection.
        async def put(i):await asyncio.to_thread(insert,i)
        async def get(i):await asyncio.to_thread(fetch,i)
        async def reopen():await asyncio.to_thread(reset)
    await put(-1)
    read=nearest if project=="serviette" else get
    async def op(method,i):
        await (put(i) if method=="write" else read(-1))
    async def cold(ids):
        await reopen()
        if project=="serviette" and name.startswith("sweep_capacity_"):
            from component_trial import dump
            from serviette_retained_search import check_retained
            from sqlalchemy.exc import DBAPIError
            try:
                receipt=await check_retained(repo,ids,vector,chunk)
            except DBAPIError as exc:
                # Keep the database error, then use the individual document API.
                dump(out/"corpus-query-failure.json",dict(error_type=type(exc).__name__,error=str(exc)[:1200]))
                await reopen()
            else:
                for key in dict.fromkeys([-1,*ids[:1],*ids[-1:]]):await get(key)
                receipt["document_chunks_checked"]=list(dict.fromkeys([-1,*ids[:1],*ids[-1:]]))
                dump(out/"retained-vector-search.json",receipt)
                return
        for start in range(0,len(ids),8):
            await asyncio.gather(*(get(i) for i in ids[start:start+8]))
        await get(-1)
    op.read_record=read
    return op,cold
