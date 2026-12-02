import datetime
from uuid import UUID
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sources/evidently/src"))
from evidently.ui.service.base import Project, User
from evidently.ui.service.storage.sql.metadata import SQLProjectMetadataStorage
from evidently.ui.service.storage.sql.models import Base
async def exercise(url,out,kind):
    """Evidently SQL monitoring project metadata with authors, project updates and fresh-engine reads."""
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    engine=create_engine(uri)
    Base.create_all(engine)
    store=SQLProjectMetadataStorage(engine)
    user=User(id=UUID(int=120),name="观测")
    for i in range(5):
        p=Project(id=UUID(int=i+1),name=f"监控 {i}",description="初始",created_at=datetime.datetime(2026,1,1))
        await store.add_project(p,user)
        p.description=f"更新 {i} 🪶"
        await store.update_project(p)
    engine.dispose()
    engine=create_engine(uri)
    cold=SQLProjectMetadataStorage(engine)
    data=[]
    for i in range(5):
        p=await cold.get_project(UUID(int=i+1))
        assert p.name==f"监控 {i}" and p.description==f"更新 {i} 🪶"
        data.append([str(p.id),p.name,p.description,p.version])
    assert await cold.get_project(UUID(int=9999)) is None
    engine.dispose()
    return data
