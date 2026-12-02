"""Grow independent documents in one collection and verify top-1 against their known embeddings."""
import asyncio
import os
import re
import sys
from pathlib import Path
from application_steady import load_module

PROJECTS={"gptresearcher","streamlitrag","paperqa","storm"}

def embed(text):
    match=re.search(r"document (-?\d+)",text)
    number=int(match.group(1))+2 if match else 0
    code=(number*2654435761)&0xffffffff
    return [1.0 if code & (1<<index) else -1.0 for index in range(32)]

async def build(project,name,out):
    root=Path(__file__).resolve().parents[1]
    url="matrixone+pymysql://root:111@127.0.0.1:16001/"+name
    def body(i):return f"document {i} 本地检索"
    if project=="paperqa":
        os.environ.update(LITELLM_LOCAL_MODEL_COST_MAP="True",PQA_HOME=str(out/"paperqa-home"))
        from lmi import EmbeddingModel
        from paperqa import Docs,Doc,Text,Settings
        from paperqa.matrixone import MatrixOneVectorStore
        class Model(EmbeddingModel):
            async def embed_documents(self,texts):return [embed(t) for t in texts]
        model=Model(name="fixture-local",ndim=32)
        cfg=Settings();cfg.texts_index_mmr_lambda=1.0
        def opened():
            index=MatrixOneVectorStore.open(url,32)
            return index,Docs(texts_index=index)
        idx,app=opened()
        async def put(i):
            doc=Doc(docname=f"paper-{i}",citation=body(i),dockey=f"doc-{i}")
            # PaperQA indexes lazily at retrieval time. Give this write its own document collection
            # backed by the shared native index and acknowledge only after durable retrieval.
            local=Docs(texts_index=idx)
            assert await local.aadd_texts([Text(text=body(i),name=f"passage-{i}",doc=doc)],doc,cfg,model)
            ranked=await local.retrieve_texts(body(i),1,cfg,model)
            assert ranked and ranked[0].doc.dockey==f"doc-{i}"
        async def get(i):
            ranked=await app.retrieve_texts(body(i),1,cfg,model)
            assert ranked and ranked[0].doc.docname==f"paper-{i}" and ranked[0].text==body(i)
        def reopen():
            nonlocal idx,app
            idx.close();idx,app=opened()
        close=lambda:idx.close()
    else:
        from langchain_core.embeddings import Embeddings
        from langchain_core.documents import Document
        class Local(Embeddings):
            def embed_query(self,text):return embed(text)
            def embed_documents(self,texts):return [embed(t) for t in texts]
        if project=="gptresearcher":
            src=root/"sources/gptresearcher/gpt_researcher/vector_store"
            Store=load_module("research_matrixone",src/"matrixone.py").MatrixOneVectorStore
            Wrapper=load_module("research_wrapper",src/"vector_store.py").VectorStoreWrapper
            def opened():return Wrapper(Store(url,Local(),32))
            app=opened()
            async def put(i):await asyncio.to_thread(app.load,[{"url":f"doc/{i}","raw_content":body(i)}])
            async def get(i):
                results=await app.asimilarity_search(body(i),1,None)
                assert results[0].metadata["source"]==f"doc/{i}" and results[0].page_content==body(i)
            def close():app.vector_store.engine.dispose()
        elif project=="streamlitrag":
            sys.path[:0]=[str(root/"sources/streamlitrag"),str(root.parent/"matrixone-langchain")]
            os.environ.update(ANONYMIZED_TELEMETRY="false",USER_AGENT="local-fixture",STREAMLIT_RAG_MATRIXONE_URL=url)
            from splitter import split_documents
            from vector_store import create_vector_db,find_similar
            def opened():return create_vector_db([],Local(),"evidence")
            app=opened()
            async def put(i):
                docs=split_documents([Document(page_content=body(i),metadata={"source":str(i)})]);await asyncio.to_thread(app.add_documents,docs)
            async def get(i):
                hits=await asyncio.to_thread(find_similar,app,body(i))
                assert hits[0].page_content==body(i) and hits[0].metadata=={}
            def close():app.engine.dispose()
        else:
            sys.path.insert(0,str(root.parent/"matrixone-langchain"));os.environ["DSP_CACHEDIR"]=str(out/"dsp-cache")
            mod=load_module("storm_retrieval",root/"sources/storm/knowledge_storm/vector_rm.py")
            def opened():
                store=mod.VectorRM("papers","fixture",device="cpu",k=1,embeddings=Local())
                store.init_matrixone_vector_db(url);return store
            app=opened()
            async def put(i):
                doc=Document(page_content=body(i),metadata={"url":f"doc/{i}","title":str(i),"description":body(i)})
                await asyncio.to_thread(app.qdrant.add_documents,[doc])
            async def get(i):
                answers=await asyncio.to_thread(app.forward,body(i),[])
                assert answers and answers[0]["url"]==f"doc/{i}" and answers[0]["snippets"]==[body(i)]
            def close():app.qdrant.engine.dispose()
        def reopen():
            nonlocal app
            close();app=opened()
    await put(-1)
    async def op(kind,i):
        if kind=="write":await put(i)
        else:await get(-1)
    async def cold(ids):
        await asyncio.to_thread(reopen)
        try:
            await get(-1)
            for first in range(0,len(ids),8):await asyncio.gather(*(get(i) for i in ids[first:first+8]))
        finally:await asyncio.to_thread(close)
    op.read_record=get
    return op,cold
