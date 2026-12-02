import os
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="qdrant"

async def exercise(url,out,kind):
    """PaperQA Docs adds paper chunks and retrieves citations after vector-store reopen, using original local Qdrant as the reference and deterministic embeddings."""
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"]="True"
    os.environ["PQA_HOME"]=str(out/"paperqa-home")
    from lmi import EmbeddingModel
    from paperqa import Docs, Doc, Text, Settings, QdrantVectorStore
    from paperqa.matrixone import MatrixOneVectorStore
    from qdrant_client import AsyncQdrantClient
    class Model(EmbeddingModel):
        async def embed_documents(self,texts):
            return [[float(s.casefold().count(w)) for w in ("ocean","robot","energy")] for s in texts]
    model=Model(name="fixture",ndim=3)
    settings=Settings()
    settings.texts_index_mmr_lambda=1.0
    def open_index():
        if kind=="qdrant":
            return QdrantVectorStore(client=AsyncQdrantClient(path=str(out/"qdrant-reference")),collection_name="papers")
        return MatrixOneVectorStore.open(make_url(url).set(drivername="matrixone+pymysql"),3)
    async def close(index):
        if kind=="qdrant":
            await index.aclose()
        else:
            index.close()
    idx=open_index()
    app=Docs(texts_index=idx)
    for n,topic in enumerate(["ocean","robot","energy"]):
        doc=Doc(docname=f"Paper{n}",citation=f"引用 {n}",dockey=f"paper-{n}")
        text=Text(text=topic+" evidence",name=f"section-{n}",doc=doc)
        assert await app.aadd_texts([text],doc,settings,model)
    assert not await app.aadd_texts([text],doc,settings,model)
    ranked=await app.retrieve_texts("robot robot",1,settings,model)
    assert ranked[0].doc.docname=="Paper1"
    await close(idx)
    idx=open_index()
    reopened=Docs(texts_index=idx)
    rows=[]
    for n,topic in enumerate(["ocean","robot","energy"]):
        hits=await reopened.retrieve_texts(topic,1,settings,model)
        assert hits and hits[0].doc.citation==f"引用 {n}"
        rows.append([hits[0].doc.docname,hits[0].name,hits[0].text])
    await close(idx)
    return rows
