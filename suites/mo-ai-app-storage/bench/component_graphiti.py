import importlib.util
from pathlib import Path
from sqlalchemy.engine import make_url
from graphiti_core.ingestion import SQLiteIngestionStateStore,MatrixOneIngestionStateStore
from graphiti_core.ingestion.state_store import CommitTurn
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("upstream_contract",ROOT/"sources/graphiti/tests/ingestion/test_state_store.py")
up=importlib.util.module_from_spec(spec);spec.loader.exec_module(up)
async def exercise(url,out,kind):
    """Graphiti ingestion admission, fenced commits, binary change sets, delta and cold reads."""
    clock=up.FakeClock()
    uri=make_url(url)
    def client():
        if kind=="sqlite":return SQLiteIngestionStateStore(uri.database,clock)
        return MatrixOneIngestionStateStore(uri.set(drivername="matrixone+pymysql").render_as_string(hide_password=False),clock)
    store=client()
    for i in range(3):
        seq=await up.admit(store,f"unit-{i}")
        assert seq==i+1
        await up.commit(store,seq,f"Δ-{i}".encode(),retain_seconds=1000)
    await store.close()
    cold=client()
    delta=await cold.load_delta(up.G,0,4,0)
    results=[(x.seq,x.payload.decode()) for x in delta]
    assert results==[(1,"Δ-0"),(2,"Δ-1"),(3,"Δ-2")]
    await cold.close()
    return results
