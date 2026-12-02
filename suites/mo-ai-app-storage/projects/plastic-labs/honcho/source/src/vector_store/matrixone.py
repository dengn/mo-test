"""Workspace-scoped Honcho message and document vectors stored in MatrixOne."""
import asyncio
import json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from src.config import settings
from . import VectorRecord, VectorStore, VectorQueryResult

class MatrixOneVectorStore(VectorStore):
    def __init__(self):
        self.dimension=settings.VECTOR_STORE.DIMENSIONS
        if not 1<=self.dimension<=16384:
            raise ValueError("Unsupported MatrixOne vector dimension")
        self.table=f"honcho_vectors_{self.dimension}"
        self.engine=create_async_engine(settings.VECTOR_STORE.MATRIXONE_URL,pool_pre_ping=True)
        self.ready=False
        self.lock=asyncio.Lock()

    async def _prepare(self):
        if self.ready:return
        async with self.lock:
            if self.ready:return
            async with self.engine.begin() as conn:
                await conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS honcho_vector_namespaces (ns VARCHAR(255) PRIMARY KEY, dimension INT NOT NULL)")
                await conn.exec_driver_sql(f"CREATE TABLE IF NOT EXISTS {self.table} (ns VARCHAR(255), doc VARCHAR(512), meta JSON NOT NULL, embedding VECF32({self.dimension}) NOT NULL, PRIMARY KEY(ns,doc))")
            self.ready=True

    async def upsert_many(self,namespace:str,vectors:list[VectorRecord])->None:
        if not vectors:return
        await self._prepare()
        records=[]
        for v in vectors:
            if len(v.embedding)!=self.dimension:raise ValueError("Unexpected embedding dimension")
            records.append(dict(ns=namespace,doc=v.id,meta=json.dumps(v.metadata,ensure_ascii=False),vec=json.dumps(v.embedding,allow_nan=False)))
        async with self.engine.begin() as conn:
            await conn.execute(text("INSERT INTO honcho_vector_namespaces VALUES (:ns,:d) ON DUPLICATE KEY UPDATE ns=VALUES(ns)"),{"ns":namespace,"d":self.dimension})
            dimension=(await conn.execute(text("SELECT dimension FROM honcho_vector_namespaces WHERE ns=:ns"),{"ns":namespace})).scalar_one()
            if dimension!=self.dimension:raise ValueError("Existing namespace has a different embedding dimension")
            await conn.execute(text(f"INSERT INTO {self.table} VALUES (:ns,:doc,:meta,:vec) ON DUPLICATE KEY UPDATE meta=VALUES(meta),embedding=VALUES(embedding)"),records)

    async def query(self,namespace,embedding,*,top_k=10,filters=None,max_distance=None,include_attributes=True):
        await self._prepare()
        params={"ns":namespace,"vec":json.dumps(embedding,allow_nan=False),"k":top_k}
        query=f"SELECT doc,meta,1-COSINE_SIMILARITY(embedding,CAST(:vec AS VECF32({self.dimension}))) AS distance FROM {self.table} WHERE ns=:ns"
        for index,(key,value) in enumerate((filters or {}).items()):
            values=value.get("in") if isinstance(value,dict) else (value if isinstance(value,list) else [value])
            if not isinstance(values,list):raise ValueError("Expected a scalar or an in-list")
            if not values:return []
            params[f"key{index}"]="$."+json.dumps(key)
            options=[]
            for j,v in enumerate(values):
                name=f"match{index}_{j}"
                params[name]=json.dumps(v,ensure_ascii=False)
                options.append(f"JSON_EXTRACT(meta,:key{index})=CAST(:{name} AS JSON)")
            query+=" AND ("+" OR ".join(options)+")"
        async with self.engine.connect() as conn:
            rows=(await conn.execute(text(query+" ORDER BY distance,doc LIMIT :k"),params)).all()
        result=[]
        for row in rows:
            score=float(row.distance)
            if max_distance is not None and score>max_distance:continue
            metadata=json.loads(row.meta) if include_attributes else {}
            if isinstance(include_attributes,list):
                metadata={k:metadata[k] for k in include_attributes if k in metadata}
            result.append(VectorQueryResult(id=row.doc,score=score,metadata=metadata))
        return result

    async def delete_many(self,namespace,ids):
        if not ids:return
        await self._prepare()
        async with self.engine.begin() as conn:
            await conn.execute(text(f"DELETE FROM {self.table} WHERE ns=:ns AND doc=:doc"),[{"ns":namespace,"doc":i} for i in ids])

    async def delete_namespace(self,namespace):
        await self._prepare()
        async with self.engine.begin() as conn:
            row=(await conn.execute(text("SELECT dimension FROM honcho_vector_namespaces WHERE ns=:ns"),{"ns":namespace})).scalar_one_or_none()
            if row is None:return
            dim=int(row)
            if not 1<=dim<=16384:raise ValueError("Invalid stored dimension")
            await conn.execute(text(f"DELETE FROM honcho_vectors_{dim} WHERE ns=:ns"),{"ns":namespace})
            await conn.execute(text("DELETE FROM honcho_vector_namespaces WHERE ns=:ns"),{"ns":namespace})

    async def probe_namespace_dim(self,namespace):
        await self._prepare()
        async with self.engine.connect() as conn:
            return (await conn.execute(text("SELECT dimension FROM honcho_vector_namespaces WHERE ns=:ns"),{"ns":namespace})).scalar_one_or_none()

    async def close(self):
        await self.engine.dispose()
