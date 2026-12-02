import importlib.util
import sqlite3
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """GPT Researcher VectorStoreWrapper loads local research documents, splits and embeds text, skips unusable rows, and retrieves ranked sources after reconnect."""
    from langchain_core.embeddings import Embeddings
    source=Path(__file__).resolve().parents[1]/"sources/gptresearcher/gpt_researcher/vector_store"
    def load(name):
        spec=importlib.util.spec_from_file_location("gpt_researcher_"+name,source/(name+".py"))
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    class LocalEmbedding(Embeddings):
        words=["ocean","robot","energy","农业"]
        def embed_query(self,text):return [float(text.casefold().count(w)) for w in self.words]
        def embed_documents(self,texts):return [self.embed_query(t) for t in texts]
    def open_store():
        if kind=="sqlite":
            from langchain_community.vectorstores.sqlitevec import SQLiteVec
            import sqlite_vec
            conn=sqlite3.connect(make_url(url).database,check_same_thread=False)
            conn.row_factory=sqlite3.Row
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
            return SQLiteVec(table="chunks",connection=conn,embedding=LocalEmbedding())
        return load("matrixone").MatrixOneVectorStore(make_url(url).set(drivername="matrixone+pymysql"),LocalEmbedding(),4)
    def close(store):
        if kind=="sqlite":store._connection.close()
        else:store.engine.dispose()
    wrapper=load("vector_store").VectorStoreWrapper
    store=open_store()
    app=wrapper(store)
    app.load([None,{"url":"no content"}])
    app.load([{"url":"water","raw_content":"ocean ocean ocean"},{"url":"tools","raw_content":"robot robot"},{"url":"climate","raw_content":"energy energy energy energy"},{"url":"crops","raw_content":"农业"}])
    close(store)
    store=open_store()
    app=wrapper(store)
    ranked=[]
    for query,expected in [("ocean ocean ocean","water"),("robot robot","tools"),("农业","crops")]:
        result=await app.asimilarity_search(query,1,None)
        assert result[0].metadata["source"]==expected
        ranked.append([result[0].metadata["source"],result[0].page_content])
    if kind=="matrixone":
        selected=await app.asimilarity_search("ocean",2,{"source":"tools"})
        assert [r.metadata["source"] for r in selected]==["tools"]
    close(store)
    return ranked
