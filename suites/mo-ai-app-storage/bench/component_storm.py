import importlib.util
import os
from pathlib import Path
from sqlalchemy.engine import make_url

REFERENCE_BACKEND="qdrant"

async def exercise(url,out,kind):
    """Stanford STORM VectorRM.forward retrieves citations and snippets from local private documents with offline Qdrant as its reference and checks the same queries after reconnect."""
    os.environ["DSP_CACHEDIR"]=str(out/"dspy-cache")
    from langchain_core.documents import Document
    from langchain_core.embeddings import Embeddings
    from qdrant_client import QdrantClient,models
    root=Path(__file__).resolve().parents[1]
    spec=importlib.util.spec_from_file_location("storm_vector_rm",root/"sources/storm/knowledge_storm/vector_rm.py")
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    class Vectors(Embeddings):
        def embed_query(self,s):return [float(w in s) for w in ("ocean","robot","energy")]
        def embed_documents(self,values):return [self.embed_query(s) for s in values]
    folder=str(out/"qdrant-storm")
    collection="reports"
    def opened():
        rm=module.VectorRM(collection,"fixture",device="cpu",k=1,embeddings=Vectors())
        if kind=="qdrant":
            rm.init_offline_vector_db(folder)
        else:
            rm.init_matrixone_vector_db(make_url(url).set(drivername="matrixone+pymysql"))
        return rm
    if kind=="qdrant":
        q=QdrantClient(path=folder)
        q.create_collection(collection,vectors_config=models.VectorParams(size=3,distance=models.Distance.COSINE))
        q.close()
    engine=opened()
    docs=[Document(page_content=w+" evidence",metadata={"url":"local/"+w,"title":w,"description":"资料 "+w}) for w in ("ocean","robot","energy")]
    engine.qdrant.add_documents(docs)
    assert engine.forward("robot",[])[0]["title"]=="robot"
    if kind=="qdrant":engine.client.close()
    else:engine.qdrant.engine.dispose()
    engine=opened()
    rows=engine.forward(["ocean","robot","energy"],[])
    assert [x["url"] for x in rows]==["local/ocean","local/robot","local/energy"]
    assert all(x["snippets"]==[x["title"]+" evidence"] for x in rows)
    if kind=="qdrant":engine.client.close()
    else:engine.qdrant.engine.dispose()
    return rows
