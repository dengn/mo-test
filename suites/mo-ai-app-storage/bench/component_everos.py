import json,os,sys
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """EverOS's reflection audit store writes merged memory episodes, enumerates completed clusters and purges one owner's reports within one project. The application's database and repository factory are reopened to compare the native rows to SQLite."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/everos/src"))
    from everos.config import SqliteSettings
    from everos.infra.persistence.memory_root import MemoryRoot
    from everos.infra.persistence.sqlite.sqlite_manager import SqliteDatabase
    from everos.infra.persistence.sqlite.repositories import SqliteRepos
    from everos.infra.persistence.sqlite.stores import SqliteReflectionReportStore
    from everos.memory.models import ReflectionReport
    from everos.memory.ports import Scope
    if kind=="matrixone":os.environ["EVEROS_REFLECTION_MATRIXONE_URL"]=make_url(url).set(drivername="mysql+asyncmy").render_as_string(hide_password=False)
    else:os.environ.pop("EVEROS_REFLECTION_MATRIXONE_URL",None)
    def connect():
        db=SqliteDatabase(MemoryRoot(out/(kind+"-memory")),SqliteSettings())
        repo=SqliteRepos.over(db).reflection_report
        return db,repo,SqliteReflectionReportStore(repo)
    def scope(project):return Scope(app_id="app",project_id=project,owner_id="u",owner_type="user")
    db,repo,store=connect()
    members=[("入口-"+str(i),"episode") for i in range(30)]
    try:
        await db.create_schema()
        for k,project in enumerate(("red","red","blue")):
            await store.create(ReflectionReport(id=f"r{k}",cluster_id=f"c{k}",owner_id="u",app_id="app",project_id=project,mode="init",source_members=members,merged_entry_id=f"m{k}",deprecated_fact_count=k))
        assert await store.reflected_cluster_ids(scope("red"))=={"c0","c1"}
        assert await store.delete_for_owner(scope("blue"))==1
    finally:await db.dispose()
    db,repo,store=connect()
    try:
        row=await repo.get_latest_for_cluster("c1")
        assert row and row.source_count==30 and row.merged_entry_id=="m1" and json.loads(row.source_members)[-1]=={"member_id":"入口-29","member_type":"episode"}
        assert await repo.get_latest_for_cluster("c2") is None and not await store.reflected_cluster_ids(scope("blue"))
        result=sorted(await store.reflected_cluster_ids(scope("red")))
        assert result==["c0","c1"]
        return [result,row.merged_entry_id,row.source_count]
    finally:await db.dispose()
