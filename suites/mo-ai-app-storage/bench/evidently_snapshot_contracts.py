"""Run Evidently's unchanged snapshot/metric test functions with SQLite and MatrixOne fixtures."""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID

ROOT=Path(__file__).resolve().parents[1]
CASE_FILE=ROOT/"sources/evidently/tests/future/test_ui/test_sql_data_storage.py"
sys.path.insert(0, str(ROOT / "sources/evidently/src"))
BENCH=ROOT/"bench"
sys.path.append(str(ROOT/"venv/lib/python3.12/site-packages"))
import pytest


def source_tests():
    spec=importlib.util.spec_from_file_location("evidently_upstream_metric_tests",CASE_FILE)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {name:value for name,value in vars(mod).items() if name.startswith("test_") and
        __import__("inspect").iscoroutinefunction(value)}


if os.environ.get("EVIDENTLY_TEST_MODE"):
    upstream=source_tests()
    globals().update(upstream)


@pytest.fixture
def test_project_id():
    from evidently.legacy.core import new_id
    return new_id()


@pytest.fixture
def test_user():
    from evidently.ui.service.base import User
    return User(id=UUID(int=0),name="Test User")


@pytest.fixture
def test_project():
    from evidently.ui.service.base import Project
    return Project(id=UUID(int=0),name="Test Project",description="A test project")


@pytest.fixture
def sqlite_engine(request):
    from sqlalchemy import create_engine,select
    from sqlalchemy.orm import Session
    from evidently.ui.service.storage.sql.models import Base,PointSQLModel,ProjectSQLModel,SnapshotSQLModel
    from app_sweep import create
    from component_trial import dump

    folder=Path(os.environ["EVIDENTLY_CASE"])
    backend=os.environ["EVIDENTLY_TEST_MODE"]
    key=request.node.name
    index=sorted(upstream).index(key)
    if backend=="sqlite":
        url="sqlite:///"+str(folder/(key+".sqlite"))
    else:
        name=folder.name+"_"+str(index)
        create(name)
        url="matrixone+pymysql://root:111@127.0.0.1:16001/"+name
    engine=create_engine(url)
    Base.create_all(engine)
    yield engine
    engine.dispose()
    fresh=create_engine(url)
    with Session(fresh) as s:
        points=[(r.metric_type,r.value,r.params) for r in s.scalars(select(PointSQLModel))]
        result=dict(projects=len(list(s.scalars(select(ProjectSQLModel.id)))),
                    snapshots=len(list(s.scalars(select(SnapshotSQLModel.id)))),
                    points=sorted(points,key=lambda row:json.dumps(row,sort_keys=True)))
    fresh.dispose()
    dump(folder/(backend+"-"+key+".json"),result)


@pytest.fixture
def data_storage(sqlite_engine):
    from evidently.ui.service.storage.sql.data import SQLDataStorage
    return SQLDataStorage(sqlite_engine)


@pytest.fixture
def metadata_storage(sqlite_engine):
    from evidently.ui.service.storage.sql.metadata import SQLProjectMetadataStorage
    return SQLProjectMetadataStorage(sqlite_engine)


def main(stage):
    from component_trial import dump
    from workload_metadata import snapshot

    att=json.loads((ROOT/"results/main-live-verified.json").read_text())
    assert stage.startswith("sweep_evidently_snapshots_"+att["sha"][:8]+"_")
    folder=ROOT/"results"/stage;folder.mkdir()
    snapshot("evidently",folder,"upstream SQL monitoring snapshots, metrics and filtered time series")
    rc={}
    with (ROOT/"results/.measurement-window.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        for backend in ("sqlite","matrixone"):
            env=dict(os.environ,EVIDENTLY_TEST_MODE=backend,EVIDENTLY_CASE=str(folder),
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
            with (folder/(backend+"-pytest.log")).open("xb") as log:
                rc[backend]=subprocess.run([ROOT/"evidently-venv/bin/python",Path(__file__),"pytest"],env=env,
                       cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,timeout=240).returncode
    dump(folder/"exit-codes.json",rc)
    assert not any(rc.values()),rc
    comparisons={}
    for native in sorted(folder.glob("matrixone-test_*.json")):
        test=native.stem.removeprefix("matrixone-")
        state=json.loads(native.read_text())
        assert state==json.loads((folder/("sqlite-"+test+".json")).read_text()),test
        comparisons[test]=dict(projects=state["projects"],snapshots=state["snapshots"],points=len(state["points"]))
    assert len(comparisons)==10
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],upstream_file=CASE_FILE.name,
         upstream_file_sha256=hashlib.sha256(CASE_FILE.read_bytes()).hexdigest(),passed_per_backend=10,cold_comparisons=comparisons))


if __name__=="__main__":
    if sys.argv[1]=="pytest":
        raise SystemExit(pytest.main(["-p","pytest_asyncio.plugin","-q","--tb=short",__file__]))
    main(sys.argv[1])
