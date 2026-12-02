from sqlalchemy.ext.asyncio import async_sessionmaker,create_async_engine
from basic_memory.models.project import Project
from basic_memory.utils import generate_permalink
from basic_memory.repository.project_repository import ProjectRepository

async def exercise(url,out,kind):
    """Knowledge project repository creation, lookup by four identifiers, path change and cold-read isolation."""
    repo=ProjectRepository()
    engine=create_async_engine(url)
    async with engine.begin() as conn:await conn.run_sync(Project.__table__.create)
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    async with sessions.begin() as session:
        for i in range(6):
            await repo.add(session,Project(name=f"笔记-{i}",permalink=f"notes-{i}",external_id=f"aaaaaaaa-aaaa-aaaa-aaaa-{i:012d}",description=f"文档 {i} 🪶",path=f"/notes/{i}"))
    async with sessions.begin() as session:
        item=await repo.get_by_permalink(session,generate_permalink("笔记-2"))
        assert item.name=="笔记-2"
        await repo.update_path(session,item.id,"/moved/2")
    await engine.dispose()
    engine=create_async_engine(url)
    reopened=async_sessionmaker(engine,expire_on_commit=False)
    result=[]
    async with reopened() as session:
        for i in range(6):
            name=f"笔记-{i}"
            path=("/moved/" if i==2 else "/notes/")+str(i)
            named=await repo.get_by_name(session,name)
            by_path=await repo.get_by_path(session,path)
            by_id=await repo.get_by_external_id(session,named.external_id)
            assert named.id==by_path.id==by_id.id
            assert named.description==f"文档 {i} 🪶" and named.is_active
            result.append([named.external_id,named.permalink,named.description,named.path])
        assert await repo.get_by_name(session,"never-created") is None
    await engine.dispose()
    return result
