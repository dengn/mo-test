"""MatrixOne vector storage for PaperQA Text chunks."""
import asyncio
import hashlib
import json

from lmi import EmbeddingModes
from pydantic import Field, PrivateAttr
from sqlalchemy import create_engine

from paperqa.llms import VectorStore
from paperqa.types import Text

class MatrixOneVectorStore(VectorStore):
    dimension: int = Field(ge=1,le=16384)
    _engine = PrivateAttr()

    @classmethod
    def open(cls,url,dimension):
        store=cls(dimension=dimension)
        store._engine=create_engine(url,pool_pre_ping=True)
        with store._engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("Expected a MatrixOne endpoint")
            conn.exec_driver_sql(f"CREATE TABLE IF NOT EXISTS paperqa_texts (chunk_id CHAR(64) PRIMARY KEY,payload LONGTEXT NOT NULL,embedding VECF32({dimension}) NOT NULL)")
            for payload in conn.exec_driver_sql("SELECT payload FROM paperqa_texts").scalars():
                store.texts_hashes.add(hash(Text.model_validate_json(payload)))
        return store

    async def add_texts_and_embeddings(self,texts):
        items=list(texts)
        if not items:
            return
        records=[]
        for text in items:
            if not isinstance(text,Text) or text.embedding is None or len(text.embedding)!=self.dimension:
                raise ValueError("Expected a PaperQA Text with a matching embedding")
            identity=json.dumps([str(text.doc.dockey),text.name,text.text],ensure_ascii=False)
            key=hashlib.sha256(identity.encode()).hexdigest()
            records.append((key,text.model_dump_json(),json.dumps(text.embedding,allow_nan=False)))
        def persist():
            with self._engine.begin() as conn:
                conn.exec_driver_sql("INSERT INTO paperqa_texts VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE payload=VALUES(payload),embedding=VALUES(embedding)",records)
        await asyncio.to_thread(persist)
        self.texts_hashes.update(hash(t) for t in items)

    async def similarity_search(self,query,k,embedding_model):
        if k<=0:
            return [],[]
        embedding_model.set_mode(EmbeddingModes.QUERY)
        try:
            vector=(await embedding_model.embed_documents([query]))[0]
        finally:
            embedding_model.set_mode(EmbeddingModes.DOCUMENT)
        def read():
            with self._engine.connect() as conn:
                sql=f"SELECT payload,cosine_similarity(embedding,CAST(%s AS VECF32({self.dimension}))) AS score FROM paperqa_texts ORDER BY score DESC,chunk_id LIMIT %s"
                return conn.exec_driver_sql(sql,(json.dumps(vector,allow_nan=False),int(k))).all()
        rows=await asyncio.to_thread(read)
        return [Text.model_validate_json(r.payload) for r in rows],[float(r.score) for r in rows]

    def clear(self):
        with self._engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM paperqa_texts")
        self.texts_hashes.clear()

    def close(self):
        self._engine.dispose()
