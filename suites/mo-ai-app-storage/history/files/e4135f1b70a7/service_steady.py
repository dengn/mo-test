"""Application storage contracts for datasets, histories, source ingestion and training tools."""
import asyncio
import datetime as dt
import os
import sys
import threading
from pathlib import Path
from payload_fixture import for_record

PROJECTS={"documentai","graphiti","langroid","privategpt","streamer","pyspur","superduper","shoppinggpt","sag","labelstudio","cvat","xsafeclaw"}

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    url="matrixone+pymysql://root:111@127.0.0.1:16001/"+name
    source=root/"sources"/project
    def key(i):return "item"+str(i)
    def body(i):return for_record(f"样本 {i} 🪶",i)
    ids={}
    def reopen():pass
    def thread(fn):
        async def call(*a):return await asyncio.to_thread(fn,*a)
        return call
    if project=="documentai":
        sys.path.insert(0,str(source))
        native=url.replace("matrixone+","mysql+")
        os.environ["EAER_MATRIXONE_RATE_LIMIT_URL"]=native
        from eaer.api.ratelimit import hit
        from eaer.api.matrixone_counter import counter_engine
        when=dt.datetime(2026,12,1,11,20,15,tzinfo=dt.timezone.utc)
        def put(i):assert hit(None,key(i),"query",1,when) is None
        def get(i):assert hit(None,key(i),"query",1,when)==45
        def reopen():
            counter_engine(native).dispose();counter_engine.cache_clear()
        (out/"workload-semantics.json").write_text('{"write":"first query","read":"repeat the query and verify the persisted rate limit; this also advances its counter"}')
    elif project=="langroid":
        from langroid.agent.special.sql.sql_chat_agent import SQLChatAgent,SQLChatAgentConfig
        from langroid.agent.special.sql.utils.tools import RunQueryTool
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        eng=create_engine(url)
        with eng.begin() as c:c.exec_driver_sql("CREATE TABLE evaluations (id INTEGER PRIMARY KEY, score INTEGER NOT NULL)")
        local=threading.local()
        def agent():
            if not hasattr(local,"agent"):
                local.agent=SQLChatAgent(SQLChatAgentConfig(database_session=Session(eng),llm=None,use_helper=False,allowed_statement_types=["SELECT","INSERT"]))
            return local.agent
        def execute(sql):return agent().run_query(RunQueryTool(query=sql)).split("==== result ====")[1].split("================")[0].strip()
        def put(i):assert "Rows affected: 1" in execute(f"INSERT INTO evaluations (id,score) VALUES ({int(i)},{int(i)*2})")
        def get(i):assert execute(f"SELECT score FROM evaluations WHERE id={int(i)}")==f"({i*2},)"
        def reopen():
            nonlocal local
            eng.dispose();local=threading.local()
    elif project=="pyspur":
        os.environ["SQLITE_OVERRIDE_DATABASE_URL"]=url
        import importlib,pkgutil,pyspur.models
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from pyspur.api.output_file_management import get_output_file
        from pyspur.models.output_file_model import OutputFileModel
        for entry in pkgutil.iter_modules(pyspur.models.__path__):
            if entry.name.endswith("_model"):importlib.import_module("pyspur.models."+entry.name)
        eng=create_engine(url)
        for table in ("workflows","workflow_versions","datasets","output_files","runs"):OutputFileModel.metadata.tables[table].create(eng)
        def put(i):
            with Session(eng) as s:
                row=OutputFileModel(file_name=body(i)+".jsonl",file_path=str(out/"fixture.jsonl"));s.add(row);s.commit();ids[i]=row.id
        def get(i):
            with Session(eng) as s:assert get_output_file(ids[i],s).file_name==body(i)+".jsonl"
        reopen=eng.dispose
    elif project=="superduper":
        os.environ.update(SUPERDUPER_ARTIFACT_STORE=str(out/"artifacts"),SUPERDUPER_DISABLE_TELEMETRY="1")
        from superduper import superduper,Table
        def opened():return superduper(url.replace("+pymysql",""),initialize_cluster=False)
        db=opened()
        db.apply(Table(identifier="predictions",fields={"id":"str","label":"str","score":"float"}),force=True)
        def put(i):db["predictions"].insert([{"id":key(i),"label":body(i),"score":0.5}])
        def get(i):
            row=db["predictions"].get(id=key(i));assert row is not None and row["label"]==body(i) and float(row["score"])==0.5
        def reopen():
            nonlocal db
            db.disconnect();db=opened()
    elif project=="shoppinggpt":
        from sqlalchemy import create_engine
        sys.path.insert(0,str(source))
        os.environ.update(GOOGLE_API_KEY="local-test-only",LANGCHAIN_TRACING_V2="false",SHOPPINGGPT_MATRIXONE_URL=url.replace("matrixone+pymysql","mysql"),SHOPPINGGPT_PRODUCTS_PATH=str(source/"data/products.db"))
        from shoppinggpt.tool.product_search import ProductDataLoader
        eng=create_engine(url)
        with eng.begin() as c:c.exec_driver_sql("CREATE TABLE products(product_code VARCHAR(40) PRIMARY KEY,product_name VARCHAR(255),material VARCHAR(255),size VARCHAR(255),color VARCHAR(255),brand VARCHAR(255),gender VARCHAR(255),stock_quantity INT,price BIGINT)")
        def get(i):
            with ProductDataLoader("unused") as reader:
                assert reader.execute_query("SELECT product_name,price FROM products WHERE product_code=?",(key(i),))==[{"product_name":body(i),"price":i+2}]
        def put(i):
            with eng.begin() as c:c.exec_driver_sql("INSERT INTO products(product_code,product_name,stock_quantity,price) VALUES(%s,%s,1,%s)",(key(i),body(i),i+2))
            get(i)
        reopen=eng.dispose
        (out/"workload-semantics.json").write_text('{"write":"fixture catalog import plus application product lookup","read":"read-only application product lookup","capacity":"retained searchable catalog products"}')
    elif project=="streamer":
        sys.path.insert(0,str(source));os.environ["STREAMER_DATABASE_URL"]=url
        from sqlmodel import Session
        from server.base.models.user_model import UserInfo
        from server.base.models.product_model import ProductInfo
        from server.base.models import streamer_info_model,streamer_room_model
        from server.base.database import init_db,product_db
        db=init_db.DB_ENGINE
        for model in (UserInfo,ProductInfo):model.__table__.create(db)
        with Session(db) as s:
            user=UserInfo(username="local",hashed_password="fixture");s.add(user);s.commit();uid=user.user_id
        def put(i):
            product=ProductInfo(product_id=i+2,product_name=body(i),product_class="茶",heighlights=key(i),image_path="/fixture",instruction="/tea",departure_place="杭州",delivery_company="local",selling_price=12.5,amount=9,user_id=uid)
            assert product_db.create_or_update_db_product_by_id(0,product,uid)
        def get(i):
            rows,_=asyncio.run(product_db.get_db_product_info(uid,product_id=i+2))
            assert [(r.product_name,r.selling_price,r.amount) for r in rows]==[(body(i),12.5,9)]
        reopen=db.dispose
    elif project=="xsafeclaw":
        import types
        src=source/"src";sys.path.insert(0,str(src))
        au=url.replace("+pymysql","+asyncmy")
        os.environ.update(DATABASE_URL=au,DATA_DIR=str(out/"data"))
        from xsafeclaw.config import settings
        settings.database_url=au
        from xsafeclaw import database
        from xsafeclaw.models import Session
        from xsafeclaw.runtime import RuntimeInstance,namespace_session_id,namespace_message_id
        from xsafeclaw.runtime.parsing import ParsedMessage
        from xsafeclaw.services.message_sync_service import RuntimeSyncWorker
        for dotted,folder in (("xsafeclaw.api",src/"xsafeclaw/api"),("xsafeclaw.api.routes",src/"xsafeclaw/api/routes")):
            if dotted not in sys.modules:
                pkg=types.ModuleType(dotted);pkg.__path__=[str(folder)];sys.modules[dotted]=pkg
        from xsafeclaw.api.routes.messages import get_message
        instance=RuntimeInstance(platform="openclaw",instance_id="fixture",display_name="local")
        worker=RuntimeSyncWorker(instance,None)
        stamp=dt.datetime(2026,12,1,tzinfo=dt.timezone.utc)
        sid=namespace_session_id(instance.platform,instance.instance_id,"conversation")
        await database.init_db()
        async with database.get_db_context() as s:
            s.add(Session(session_id=sid,source_session_id="conversation",platform=instance.platform,instance_id=instance.instance_id,first_seen_at=stamp))
        async def put(i):
            parsed=ParsedMessage(source_message_id=key(i),source_parent_message_id=None,role="user",timestamp=stamp,content_text=body(i))
            async with database.get_db_context() as s:await worker._sync_message(s,"conversation",sid,parsed)
        async def get(i):
            mid=namespace_message_id(instance.platform,instance.instance_id,"conversation",key(i))
            async with database.get_db_context() as s:
                row=await get_message(mid,s);assert row.content_text==body(i) and row.session_id==sid and row.role=="user"
        reopen=database.close_db
    elif project=="sag":
        from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
        from sag_api.services.auth_service import register_user,get_user
        from sag_api.core.config import settings
        from sag_api.db.models import User
        settings.allow_registration=True
        eng=create_async_engine(url.replace("+pymysql","+asyncmy"));sessions=async_sessionmaker(eng,expire_on_commit=False)
        async with eng.begin() as conn:await conn.run_sync(User.__table__.create)
        async def put(i):
            async with sessions() as s:ids[i]=(await register_user(s,email=f"qa{i+2}@example.invalid",password="local-test-only",name=body(i))).id
        async def get(i):
            async with sessions() as s:
                row=await get_user(s,ids[i]);assert row.name==body(i) and row.email==f"qa{i+2}@example.invalid"
        reopen=eng.dispose
    elif project=="graphiti":
        import component_graphiti as g
        from graphiti_core.ingestion import MatrixOneIngestionStateStore
        from graphiti_core.ingestion.state_store import CommitTurn
        clock=g.up.FakeClock()
        client=MatrixOneIngestionStateStore(url,clock)
        async def put(i):
            group=key(i);seq=await g.up.admit(client,"summary",group_id=group)
            turn=await client.begin_commit(group,seq,60.0);assert isinstance(turn,CommitTurn)
            await client.save_final(group,seq,turn.fence,body(i).encode())
            await client.finish_commit(group,seq,turn.fence,[],1000)
        async def get(i):
            rows=await client.load_delta(key(i),0,2,0)
            assert [(row.seq,row.payload.decode()) for row in rows]==[(1,body(i))]
        async def reopen():
            nonlocal client
            await client.close();client=MatrixOneIngestionStateStore(url,clock)
    elif project=="privategpt":
        sys.path.insert(0,str(source));os.environ.update(PGPT_SETTINGS_FOLDER=str(source),PGPT_HOME=str(out/"home"))
        from private_gpt.settings.settings import settings
        from private_gpt.components.persistence.persistence_component import PersistenceComponent
        from private_gpt.components.skills.repositories.skill_repository import SQLAlchemySkillRepository,CreateSkillInput
        from private_gpt.components.skills.models.skill_entities import SkillFrontmatter,SkillVersionEntity
        cfg=settings().model_copy(deep=True);cfg.database.provider=cfg.skills.database="matrixone"
        cfg.database.local_path=str(out);cfg.database.database=name;cfg.database.host="127.0.0.1";cfg.database.port=16001;cfg.database.username="root";cfg.database.password="111"
        def opened():
            cp=PersistenceComponent(cfg);return cp,SQLAlchemySkillRepository(cfg,cp)
        cp,repo=opened();cp.apply_migrations()
        async def put(i):
            now=dt.datetime(2026,12,1,tzinfo=dt.timezone.utc)
            ver=SkillVersionEntity(id=key(i)+"-1",skill_id=key(i),version="1",frontmatter=SkillFrontmatter(name="summary",description=body(i)),storage_prefix=key(i)+"/1",created_at=now)
            await repo.create_skill(CreateSkillInput(id=key(i),collection="local",display_title=key(i),source="custom",loading="lazy",created_at=now,initial_version=ver))
        async def get(i):
            row=await repo.get_version(key(i),"1","local");assert row and row.frontmatter.description==body(i)
        async def reopen():
            nonlocal cp,repo
            await cp.get_client("matrixone").close();cp,repo=opened()
    elif project in {"labelstudio","cvat"}:
        from django_steady import setup
        put,get,reopen=await asyncio.to_thread(setup,project,root,name,out)
    else:raise ValueError(project)
    if project not in {"sag","graphiti","privategpt","xsafeclaw"}:put,get,reopen=thread(put),thread(get),thread(reopen)
    await put(-1)
    async def op(kind,i):
        if kind=="write":await put(i)
        else:await get(-1)
    async def cold(ids):
        await reopen();await get(-1)
        for n in range(0,len(ids),8):await asyncio.gather(*(get(i) for i in ids[n:n+8]))
    op.read_record=get
    return op,cold
