"""Shared-database workload for newly validated source adapters."""
import asyncio
import json
import os
import sys
from pathlib import Path
from payload_fixture import for_record
from metagpt_volume_readback import skill_embeddings

PROJECTS = {"octop", "metagpt", "besser", "bisheng"}


async def build(project, name, out):
    root = Path(__file__).resolve().parents[1]
    url = "mysql+pymysql://root:111@127.0.0.1:16001/" + name

    if project == "octop":
        sys.path.insert(0, str(root/"sources/octop/src"))
        from octop.infra.db.repos.skill_packages import SkillPackageRepo
        os.environ["OCTOP_MATRIXONE_SKILL_PACKAGES_URL"] = url
        repo = SkillPackageRepo.from_pool(None)
        def put(i):
            repo.create(id=str(i),name=f"技能-{i}",description=f"第{i}项",created_by="isolated")
        def get(i):
            r=repo.get(str(i))
            assert (r.name,r.description)==(f"技能-{i}",f"第{i}项")
        def reopen():
            nonlocal repo
            repo._db.close()
            repo=SkillPackageRepo.from_pool(None)
    elif project == "metagpt":
        import types
        sys.path.insert(0,str(root/"sources/metagpt"))
        key="metagpt.document_store"
        pkg=types.ModuleType(key)
        pkg.__path__=[str(root/"sources/metagpt/metagpt/document_store")]
        sys.modules[key]=pkg
        from metagpt.document_store.chromadb_store import ChromaStore
        os.environ["METAGPT_MATRIXONE_SKILLS_URL"]=url
        def new():
            return ChromaStore("skill_manager",get_or_create=True,embedding_function=skill_embeddings)
        repo=new()
        def put(i):
            repo.add(f"skill {i}",{"name":for_record(str(i),i)},str(i))
        def get(i):
            row=repo.search(f"skill {i}",1)
            assert row["ids"]==[[str(i)]] and row["metadatas"]==[[{"name":for_record(str(i),i)}]]
            assert row["documents"]==[[f"skill {i}"]] and abs(float(row["distances"][0][0]))<1e-9
        def reopen():
            nonlocal repo
            repo.client.close()
            repo=new()
    elif project == "besser":
        from component_besser import durable_modules
        manager,events=durable_modules()
        def new():
            return manager.open_run_store(url.replace("mysql+pymysql:", "matrixone:"))
        repo=new()
        def put(i):
            token=f"run-{i}"
            repo.begin_run(token)
            repo.append(token,events.format_sse(events.TextDeltaEvent(delta=token)))
            repo.set_status(token,"succeeded",terminal_event="done")
        def get(i):
            token=f"run-{i}"
            assert repo.get_run(token).status=="succeeded"
            assert repo.events_after(token,0)[0].payload["delta"]==token
        def reopen():
            nonlocal repo
            repo.close()
            repo=new()
    else:
        from uuid import UUID
        sys.path.insert(0,str(root/"sources/bisheng/src/backend"))
        from bisheng.chat_session.domain.models.project import ChatProject,ChatProjectMembership
        from bisheng.chat_session.domain.schemas.projects import CreateProject,ProjectActor
        from bisheng.chat_session.domain.repositories.project_repository import ProjectRepository
        from bisheng.core.context.manager import app_context
        from bisheng.core.database.manager import DatabaseManager,sync_get_database_connection
        app_context.register_context(DatabaseManager(url.replace("mysql+pymysql:","matrixone+pymysql:")),lazy=True)
        connection=sync_get_database_connection()
        for model in (ChatProject,ChatProjectMembership):
            model.__table__.create(connection.engine)
        repo=ProjectRepository()
        actor=ProjectActor(1,1)
        def put(i):
            ident=UUID(int=i+2)
            response=repo.execute(actor,CreateProject(operation="create",project_id=ident,name=f"项目{i}"))
            assert response["outcome"]["project_id"]==str(ident)
        def get(i):
            ident=UUID(int=i+2)
            assert repo.transaction(actor,lambda db:repo.project(db,actor,ident).name)==f"项目{i}"
        def reopen():
            connection.engine.dispose()

    async def op(method, i):
        await asyncio.to_thread(put if method=="write" else get,i if method=="write" else -1)
    async def cold(ids):
        await asyncio.to_thread(reopen)
        if project=="metagpt" and name.startswith("sweep_capacity_") and len(ids)>1024:
            from metagpt_volume_readback import reconcile
            await asyncio.to_thread(get,-1)
            await asyncio.to_thread(reconcile,repo,[-1,*ids],out)
            return
        for start in range(0,len(ids),16):
            await asyncio.gather(*(asyncio.to_thread(get,i) for i in ids[start:start+16]))
        await asyncio.to_thread(get,-1)
    await asyncio.to_thread(put,-1)
    async def lookup(i):await asyncio.to_thread(get,i)
    op.read_record=lookup
    return op,cold
