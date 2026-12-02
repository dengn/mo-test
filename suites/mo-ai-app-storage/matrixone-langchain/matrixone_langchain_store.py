"""Persistent LangChain vector collections backed by MatrixOne's native VECF32 type."""
import json
from uuid import uuid4

from langchain_core.documents import Document
from langchain_core.vectorstores import VectorStore
from sqlalchemy import create_engine

class MatrixOneStore(VectorStore):
    def __init__(self, url, collection_name, embedding):
        self._embedding=embedding
        self.collection_name=collection_name
        self.dimension=len(embedding.embed_query("vector dimension"))
        if not (1<=self.dimension<=16384 and 0<len(collection_name)<=191):
            raise ValueError("Invalid vector dimension or collection name")
        self.table=f"lc_documents_{self.dimension}"
        self.engine=create_engine(url,pool_pre_ping=True)
        with self.engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("Expected MatrixOne")
            conn.exec_driver_sql(f"CREATE TABLE IF NOT EXISTS {self.table} (collection_name VARCHAR(191),doc_id VARCHAR(191),body LONGTEXT NOT NULL,metadata JSON NOT NULL,embedding VECF32({self.dimension}) NOT NULL,PRIMARY KEY(collection_name,doc_id))")

    def count(self):
        with self.engine.connect() as conn:
            return conn.exec_driver_sql(f"SELECT COUNT(*) FROM {self.table} WHERE collection_name=%s",(self.collection_name,)).scalar_one()

    @property
    def embeddings(self):
        return self._embedding

    def add_texts(self,texts,metadatas=None,ids=None,**kwargs):
        texts=list(texts)
        if not texts:
            return []
        vectors=self._embedding.embed_documents(texts)
        identifiers=list(ids) if ids is not None else [str(uuid4()) for _ in texts]
        metadata=list(metadatas) if metadatas is not None else [{} for _ in texts]
        records=[]
        for key,body,meta,vector in zip(identifiers,texts,metadata,vectors,strict=True):
            if len(vector)!=self.dimension:
                raise ValueError("Embedding dimension mismatch")
            records.append((self.collection_name,key,body,json.dumps(meta,ensure_ascii=False),json.dumps(vector,allow_nan=False)))
        with self.engine.begin() as conn:
            conn.exec_driver_sql(f"INSERT INTO {self.table} VALUES(%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE body=VALUES(body),metadata=VALUES(metadata),embedding=VALUES(embedding)",records)
        return identifiers

    def similarity_search_with_score(self,query,k=4,**kwargs):
        if k<=0:
            return []
        args=[json.dumps(self._embedding.embed_query(query),allow_nan=False),self.collection_name]
        sql=f"SELECT body,metadata,l2_distance(embedding,CAST(%s AS VECF32({self.dimension}))) AS distance FROM {self.table} WHERE collection_name=%s"
        for name,value in (kwargs.get("filter") or {}).items():
            if not isinstance(value,str):
                raise ValueError("Metadata filter needs string equality")
            sql+=" AND JSON_UNQUOTE(JSON_EXTRACT(metadata,%s))=%s"
            args.extend(["$."+json.dumps(name),value])
        with self.engine.connect() as conn:
            result=conn.exec_driver_sql(sql+" ORDER BY distance,doc_id LIMIT %s",(*args,int(k))).all()
        return [(Document(page_content=r.body,metadata=json.loads(r.metadata)),float(r.distance)) for r in result]

    def similarity_search(self,query,k=4,**kwargs):
        return [doc for doc,_ in self.similarity_search_with_score(query,k,**kwargs)]

    @classmethod
    def from_texts(cls,texts,embedding,metadatas=None,*,url,collection_name,**kwargs):
        result=cls(url,collection_name,embedding)
        result.add_texts(texts,metadatas,**kwargs)
        return result
