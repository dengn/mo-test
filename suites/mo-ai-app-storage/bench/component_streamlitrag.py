import os
import sys
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="chroma"

async def exercise(url,out,kind):
    """Streamlit LangChain RAG's document splitting, vector database factory and similarity lookup. Compare its persisted Chroma collection to native MatrixOne on the same documents."""
    root=Path(__file__).resolve().parents[1]
    sys.path[:0]=[str(root/"sources/streamlitrag"),str(root.parent/"matrixone-langchain")]
    source=out/("streamlit-"+kind)
    source.mkdir()
    before=Path.cwd()
    os.chdir(source)
    try:
        os.environ.update(ANONYMIZED_TELEMETRY="false",USER_AGENT="local-db-test")
        from langchain_core.documents import Document
        from vector_store import create_vector_db,find_similar
        from splitter import split_documents
        class Embedding:
            def embed_query(self,text):
                return [float(text.lower().count(w)) for w in ("ocean","robot","energy")]
            def embed_documents(self,texts):
                return [self.embed_query(t) for t in texts]
        if kind=="matrixone":
            os.environ["STREAMLIT_RAG_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
        else:
            os.environ.pop("STREAMLIT_RAG_MATRIXONE_URL",None)
        documents=[Document(page_content=w+" evidence",metadata={"source":w}) for w in ("ocean","robot","energy")]
        db=create_vector_db(split_documents(documents),Embedding(),"research-snippets")
        assert find_similar(db,"robot")[0].page_content=="robot evidence"
        if kind=="chroma":
            db.persist()
            # Reopen the original Chroma collection without adding the documents again.
            from langchain_community.vectorstores import Chroma
            db=Chroma(collection_name="research-snippets",embedding_function=Embedding(),persist_directory="store/research-snippets")
        else:
            db.engine.dispose()
            db=create_vector_db([],Embedding(),"research-snippets")
        result=[]
        for word in ("ocean","robot","energy"):
            hit=find_similar(db,word)[0]
            assert hit.page_content==word+" evidence"
            result.append([word,hit.page_content])
        return result
    finally:
        os.chdir(before)
