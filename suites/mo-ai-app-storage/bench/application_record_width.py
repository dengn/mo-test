"""Exercise large business records through the apps, including upgrades with existing data."""
import asyncio
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
SIZES = (128, 65536, 1048576)
COLUMNS = {"kag": ("kag_checkpoints", "payload"), "evidently": ("projects", "description"),
           "everos": ("reflection_report", "source_members"), "superagi": ("agent_execution_feeds", "feed")}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def value(size):
    tail = "🪶存档".encode()
    return ("0123456789abcdefghijklmnopqrstuvwxyz" * (size // 36 + 1))[:size-len(tail)] + tail.decode()


def alembic_feed(engine, source, method):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = source / "migrations/versions/6e9c013e68bb_widen_agent_execution_feed.py"
    spec = importlib.util.spec_from_file_location("feed_width", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
        getattr(migration, method)()


async def operations(project, source, database, state, native, upgraded):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.engine import make_url
    native_url = "matrixone+pymysql://root:111@127.0.0.1:16001/" + database
    url = native_url if native else "sqlite:///" + str(state / "reference.sqlite")
    if project == "kag":
        from kag.common import checkpointer as module
        manager = module.CheckpointerManager
        if native:
            os.environ["KAG_CHECKPOINT_MATRIXONE_URL"] = native_url.replace("matrixone+", "mysql+")
        store = manager.get_checkpointer({"type": "matrixone" if native else "diskcache", "ckpt_dir": str(state / database)})
        async def put(i, body):
            store.write_to_ckpt(str(i), {"seq": i, "value": body})
        async def get(i):
            if str(i) not in store:
                return None
            record = store.read_from_ckpt(str(i))
            assert record["seq"] == i
            return record["value"]
        async def close():
            manager.close()
    elif project == "everos":
        from everos.infra.persistence.sqlite import sqlite_manager as module
        from everos.infra.persistence.memory_root import MemoryRoot
        from everos.infra.persistence.sqlite.repositories import SqliteRepos
        from everos.infra.persistence.sqlite.stores import SqliteReflectionReportStore
        from everos.config import SqliteSettings
        from everos.memory.models import ReflectionReport
        if native:
            os.environ["EVEROS_REFLECTION_MATRIXONE_URL"] = make_url(native_url).set(drivername="mysql+asyncmy").render_as_string(hide_password=False)
        else:
            os.environ.pop("EVEROS_REFLECTION_MATRIXONE_URL", None)
        db = module.SqliteDatabase(MemoryRoot(state / database), SqliteSettings())
        await db.create_schema()
        repo = SqliteRepos.over(db).reflection_report
        store = SqliteReflectionReportStore(repo)
        async def put(i, body):
            await store.create(ReflectionReport(id=str(i),cluster_id="c"+str(i),owner_id="u",app_id="a",project_id="p",mode="init",
                               source_members=[(body,"episode")],merged_entry_id="m"+str(i),deprecated_fact_count=0))
        async def get(i):
            row = await repo.get_latest_for_cluster("c"+str(i))
            if row is None:
                return None
            members = json.loads(row.source_members)
            assert row.id == str(i) and row.source_count == len(members) == 1 and row.merged_entry_id == "m"+str(i)
            assert members[0]["member_type"] == "episode"
            return members[0]["member_id"]
        close = db.dispose
    elif project == "evidently":
        from evidently.ui.service.storage.sql import models as module
        from evidently.ui.service.storage.sql.metadata import SQLProjectMetadataStorage
        from evidently.ui.service.base import Project, User
        engine = create_engine(url)
        module.Base.create_all(engine)
        store = SQLProjectMetadataStorage(engine)
        async def put(i, body):
            await store.add_project(Project(id=UUID(int=i),name="field"+str(i),description=body,
                                    created_at=datetime.datetime(2026,1,1)),User(id=UUID(int=711),name="bench"))
        async def get(i):
            row = await store.get_project(UUID(int=i))
            if row is None:
                return None
            assert row.id == UUID(int=i) and row.name == "field"+str(i)
            return row.description
        async def close():
            engine.dispose()
    else:
        from superagi.models import agent_execution_feed as module
        from superagi.models.agent_execution import AgentExecution
        engine = create_engine(url)
        for cls in (AgentExecution, module.AgentExecutionFeed):
            cls.__table__.create(engine, checkfirst=True)
        if upgraded:
            alembic_feed(engine,source,"upgrade")
        async def put(i, body):
            with Session(engine) as session:
                run = AgentExecution(agent_id=7,name="field"+str(i),status="RUNNING",current_feed_group_id="group")
                session.add(run)
                session.flush()
                session.add(module.AgentExecutionFeed(agent_execution_id=run.id,role="system",feed="Tool lookup "+body,feed_group_id="group"))
                session.commit()
        async def get(i):
            with Session(engine) as session:
                run = session.query(AgentExecution).filter_by(name="field"+str(i)).one_or_none()
                if run is None:
                    return None
                feed=module.AgentExecutionFeed.get_last_tool_response(session,run.id,"lookup")
                assert feed.startswith("Tool lookup ")
                return feed.removeprefix("Tool lookup ")
        async def close():
            engine.dispose()
    actual = Path(module.__file__).resolve()
    assert actual.is_relative_to(source), (actual,source)
    return put, get, close, str(actual)


async def child(project, source, out, database, phase):
    source = source.resolve()
    sys.path.insert(0, str(source / "src" if project in {"everos", "evidently"} else source))
    native = phase != "reference"
    upgrade = phase == "upgrade"
    acknowledgements, rejected = [], []
    put, get, close, module = await operations(project,source,database,out,native,upgrade)
    try:
        for i,size in enumerate(SIZES,1):
            body = value(size)
            assert len(body.encode()) == size
            if upgrade and i == 1:
                assert await get(i) == body
                acknowledgements.append(size)
                continue
            try:
                await put(i,body)
            except Exception as exc:
                native_error = str(getattr(exc,"orig",exc)).splitlines()[0]
                assert phase == "legacy" and size > 128 and "1406" in native_error and "larger than Dest length" in native_error, native_error
                rejected.append({"bytes":size,"database_error":native_error[:400]})
            else:
                assert not (phase == "legacy" and size > 128), (phase,size)
                acknowledgements.append(size)
    finally:
        await close()
    _, get, close, _ = await operations(project,source,database,out,native,upgrade)
    cold = {}
    try:
        for i,size in enumerate(SIZES,1):
            fetched = await get(i)
            if size in acknowledgements:
                assert fetched == value(size)
                cold[str(size)] = digest(fetched.encode())
            else:
                assert fetched is None
    finally:
        await close()
    proof = dict(phase=phase, database=database, source=str(source), imported_module=module, process=os.getpid(),
                 acknowledged=acknowledgements, rejected=rejected, reopened_sha256=cold)
    if native:
        from sqlalchemy import create_engine
        db = create_engine("mysql+pymysql://root:111@127.0.0.1:16001/"+database)
        with db.connect() as conn:
            info=conn.exec_driver_sql("SELECT data_type,is_nullable FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s", COLUMNS[project]).one()
            proof["schema"] = list(info)
        if project == "superagi" and upgrade:
            try:
                alembic_feed(db,source,"downgrade")
            except RuntimeError as exc:
                assert "exceeds the TEXT byte limit" in str(exc)
                proof["downgrade_with_large_rows"] = str(exc)
            else:
                raise AssertionError("Downgrade permitted truncation")
        db.dispose()
        assert (info[0].lower()=="longtext") == (phase != "legacy"), info
    dump(out/(phase+".json"),proof)


def run(project, name):
    from app_sweep import create
    out = RESULTS/name
    out.mkdir()
    new,old = ROOT/"sources"/(project+"-large-records"), ROOT.parent/"sources"/project
    env = dict(os.environ,PYTHONPATH=str(ROOT.parent/"matrixone-sqlalchemy"),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",TOKENIZERS_PARALLELISM="false")
    with (RESULTS/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        for phase,source,suffix in (("reference",new,"_ref"),("legacy",old,"_old"),("upgrade",new,"_old"),("fresh",new,"")):
            database = name+suffix
            if phase in ("legacy","fresh"):
                create(database)
            with (out/(phase+".log")).open("w") as log:
                subprocess.run([ROOT/(project+"-venv")/"bin/python",__file__,"child",project,source,out,database,phase],
                               env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        records={p:json.loads((out/(p+".json")).read_text()) for p in ("reference","legacy","upgrade","fresh")}
        assert records["reference"]["reopened_sha256"] == records["upgrade"]["reopened_sha256"] == records["fresh"]["reopened_sha256"]
        assert records["legacy"]["schema"][1] == records["upgrade"]["schema"][1] == records["fresh"]["schema"][1]
        candidate = RESULTS/(project+"-large-records")/"candidate.patch"
        oldpatch=candidate.with_name("baseline.patch")
        dump(out/"verified.json",dict(project=project,app_commit=subprocess.check_output(["git","-C",new,"rev-parse","HEAD"],text=True).strip(),
             matrixone=json.loads((RESULTS/"main-live-verified.json").read_text()),candidate_sha256=digest(candidate.read_bytes()),
             baseline_sha256=digest(oldpatch.read_bytes()) if oldpatch.exists() else None,column=COLUMNS[project],phases=records))


if __name__ == "__main__":
    if sys.argv[1] == "child":
        _,_,key,src,folder,db,phase=sys.argv
        asyncio.run(child(key,Path(src),Path(folder),db,phase))
    else:
        run(*sys.argv[1:])
