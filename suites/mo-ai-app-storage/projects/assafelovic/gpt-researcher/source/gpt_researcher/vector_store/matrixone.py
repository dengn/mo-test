"""A LangChain vector store for GPT Researcher's document loading and retrieval."""
import json
from uuid import uuid4

from langchain_core.documents import Document
from langchain_core.vectorstores import VectorStore
from sqlalchemy import create_engine

class MatrixOneVectorStore(VectorStore):
    def __init__(self, url, embedding, dimensions):
        if not isinstance(dimensions,int) or not 1 <= dimensions <= 16384:
            raise ValueError("Invalid embedding dimension")
        self.embedding = embedding
        self.dimensions = dimensions
        self.engine = create_engine(url, pool_pre_ping=True)
        with self.engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("Expected a MatrixOne vector database")
            conn.exec_driver_sql(f"CREATE TABLE IF NOT EXISTS researcher_chunks (id VARCHAR(128) PRIMARY KEY, content LONGTEXT NOT NULL, metadata JSON NOT NULL, embedding VECF32({dimensions}) NOT NULL)")

    def _vector(self, vector):
        if len(vector) != self.dimensions:
            raise ValueError("Embedding dimension mismatch")
        return json.dumps(list(vector), allow_nan=False)

    def add_texts(self, texts, metadatas=None, *, ids=None, **kwargs):
        texts=list(texts)
        if not texts:
            return []
        ids=list(ids) if ids is not None else [str(uuid4()) for _ in texts]
        metadata=list(metadatas) if metadatas is not None else [{} for _ in texts]
        if len(ids)!=len(texts) or len(metadata)!=len(texts):
            raise ValueError("Mismatched document, metadata and ID counts")
        embeddings=self.embedding.embed_documents(texts)
        records=[(key,body,json.dumps(meta,ensure_ascii=False),self._vector(vec))
                 for key,body,meta,vec in zip(ids,texts,metadata,embeddings,strict=True)]
        with self.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO researcher_chunks(id,content,metadata,embedding) VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE content=VALUES(content), metadata=VALUES(metadata), embedding=VALUES(embedding)",records)
        return ids

    def similarity_search(self, query, k=4, filter=None, **kwargs):
        if k <= 0:
            return []
        args=[]
        predicates=[]
        for name,value in (filter or {}).items():
            if not isinstance(value,str):
                raise ValueError("Metadata filtering supports exact string values")
            predicates.append("JSON_UNQUOTE(JSON_EXTRACT(metadata,%s))=%s")
            args.extend(["$."+json.dumps(name),value])
        where=" WHERE "+" AND ".join(predicates) if predicates else ""
        sql="SELECT content,metadata FROM researcher_chunks"+where+f" ORDER BY l2_distance(embedding,CAST(%s AS VECF32({self.dimensions}))),id LIMIT %s"
        with self.engine.connect() as conn:
            rows=conn.exec_driver_sql(sql,(*args,self._vector(self.embedding.embed_query(query)),int(k))).all()
        return [Document(page_content=body,metadata=json.loads(metadata)) for body,metadata in rows]

    @classmethod
    def from_texts(cls,texts,embedding,metadatas=None,*,url,dimensions,**kwargs):
        store=cls(url,embedding,dimensions)
        store.add_texts(texts,metadatas,**kwargs)
        return store
