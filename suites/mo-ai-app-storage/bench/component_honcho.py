import os
import sys
from pathlib import Path
REFERENCE_BACKEND="qdrant"

async def exercise(url,out,kind):
    """Honcho message and document vector stores upsert, select, filter, delete and reopen independent namespaces against the original local Qdrant backend."""
    root=Path(__file__).resolve().parents[1]
    os.environ.update(PYTHON_DOTENV_DISABLED="1",VECTOR_STORE_DIMENSIONS="3")
    sys.path.insert(0,str(root/"sources/honcho"))
    from src.config import settings
    from src.vector_store import VectorRecord,get_external_vector_store
    from src.vector_store.qdrant import QdrantVectorStore
    from qdrant_client import AsyncQdrantClient
    settings.VECTOR_STORE.DIMENSIONS=3
    def new():
        if kind=="qdrant":
            return QdrantVectorStore(AsyncQdrantClient(path=str(out/"qdrant-honcho")))
        settings.VECTOR_STORE.TYPE="matrixone";settings.VECTOR_STORE.MATRIXONE_URL=url
        get_external_vector_store.cache_clear()
        return get_external_vector_store()
    store=new()
    def row(key,v,genre):return VectorRecord(id=key,embedding=v,metadata={"genre":genre,"label":key})
    await store.upsert_many("docs",[row("r",[1.,0.,0.],"a"),row("e",[0.,1.,0.],"b"),row("x",[0.,0.,1.],"b")])
    await store.upsert_many("docs",[row("r",[1.,0.,0.],"c")])
    await store.upsert_many("msg",[row("r",[0.,1.,0.],"private")])
    await store.delete_many("docs",["x"])
    await store.close()
    store=new()
    try:
        assert await store.probe_namespace_dim("docs")==3
        hits=await store.query("docs",[1.,0.,0.],top_k=4,filters={"genre":{"in":["c","b"]}},include_attributes=["genre"])
        result=[[h.id,round(h.score,5),h.metadata] for h in hits]
        assert result==[["r",0.,{"genre":"c"}],["e",1.,{"genre":"b"}]],result
        assert [h.id for h in await store.query("docs",[0.,1.,0.],max_distance=.1)]==["e"]
        await store.delete_namespace("msg")
        assert await store.probe_namespace_dim("msg") is None
        return result
    finally:await store.close()
