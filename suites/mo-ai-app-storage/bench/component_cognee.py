import os
from pathlib import Path
from uuid import UUID
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Cognee's dataset methods create user-scoped IDs, return the same dataset on repeat, and preserve separate owners across a reconnect."""
    uri=make_url(url)
    os.environ.update(DB_PROVIDER=kind,DB_NAME=Path(uri.database).name,DB_PATH=str(Path(uri.database).parent) if kind=="sqlite" else str(out),DB_HOST=uri.host or "localhost",DB_PORT=str(uri.port or 16001),DB_USERNAME=uri.username or "",DB_PASSWORD=uri.password or "",TELEMETRY_DISABLED="true",SYSTEM_ROOT_DIRECTORY=str(out/"cognee-system"),DATA_ROOT_DIRECTORY=str(out/"cognee-data"))
    from cognee.infrastructure.databases.relational import get_relational_engine
    from cognee.infrastructure.databases.relational.config import get_relational_config
    from cognee.modules.data.methods.create_dataset import create_dataset
    from cognee.modules.data.methods.get_dataset import get_dataset
    from cognee.modules.data.models import Dataset,Data
    from cognee.modules.users.models import User
    get_relational_config.cache_clear()
    adapter=get_relational_engine()
    assert adapter.engine.url.database==uri.database
    async with adapter.engine.begin() as c:
        for table in (Dataset.__table__,Data.__table__):await c.run_sync(table.create)
    ids=[]
    for i in (1,2):
        user=User(id=UUID(int=i),tenant_id=None,email=f"local-{i}@example.invalid")
        ds=await create_dataset("数据集 🪶",user)
        same=await create_dataset("数据集 🪶",user)
        assert ds.id==same.id
        ids.append(ds.id)
    assert ids[0]!=ids[1]
    await adapter.engine.dispose()
    results=[]
    for i,dsid in enumerate(ids,1):
        ds=await get_dataset(UUID(int=i),dsid)
        assert ds is not None and ds.name=="数据集 🪶" and ds.owner_id==UUID(int=i)
        results.append([str(ds.id),str(ds.owner_id),ds.name])
    assert await get_dataset(UUID(int=2),ids[0]) is None
    await adapter.engine.dispose()
    return results
