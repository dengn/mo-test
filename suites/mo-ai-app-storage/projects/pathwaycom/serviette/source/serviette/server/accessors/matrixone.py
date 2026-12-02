"""Native MatrixOne vector retrieval and Pathway snapshot updates."""
from __future__ import annotations

import asyncio
import json

from sqlalchemy import create_engine

from serviette.server.accessors.abstract import AsyncVectorAccessor
from serviette.server.hybrid import KeywordHybridMixin


class MatrixOneAccessor(KeywordHybridMixin, AsyncVectorAccessor):
    supports_embeddings = True

    # A source may identify a document by path, id or name.
    _document_sql = "COALESCE(" + ", ".join(
        f"CASE WHEN JSON_TYPE({value}) <> 'NULL' THEN NULLIF(JSON_UNQUOTE({value}), '') END"
        for value in ("JSON_EXTRACT(metadata, '$.path')", "JSON_EXTRACT(metadata, '$.id')", "JSON_EXTRACT(metadata, '$.name')")
    ) + ")"

    def __init__(self, config):
        self._init_hybrid(config)
        self.engine = create_engine(config.connection_string, pool_pre_ping=True)
        self.table = config.table
        self.dimension = config.embedding_dimension

    def prepare(self):
        with self.engine.begin() as db:
            db.exec_driver_sql(
                f"CREATE TABLE IF NOT EXISTS `{self.table}` (chunk_id VARCHAR(512) PRIMARY KEY,"
                f" `text` LONGTEXT NOT NULL, metadata JSON NOT NULL, embedding VECF32({self.dimension}) NOT NULL)"
            )

            column_type = db.exec_driver_sql(
                "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() "
                "AND table_name=%s AND column_name='text'", (self.table,)
            ).scalar_one()
            if column_type.lower() == "text":
                db.exec_driver_sql(f"ALTER TABLE `{self.table}` MODIFY COLUMN `text` LONGTEXT NOT NULL")

    def apply_change(self, row, is_addition):
        with self.engine.begin() as db:
            if is_addition:
                metadata = row["metadata"]
                if not isinstance(metadata, str):
                    metadata = json.dumps(metadata, ensure_ascii=False)
                vector = [float(value) for value in row["embedding"]]
                if len(vector) != self.dimension:
                    raise ValueError("Wrong embedding dimension")
                db.exec_driver_sql(
                    f"INSERT INTO `{self.table}` VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
                    "`text`=VALUES(`text`),metadata=VALUES(metadata),embedding=VALUES(embedding)",
                    (row["chunk_id"],row["text"],metadata,json.dumps(vector,allow_nan=False)),
                )
            else:
                db.exec_driver_sql(f"DELETE FROM `{self.table}` WHERE chunk_id=%s",(row["chunk_id"],))

    def _rows(self, query, args=()):
        with self.engine.connect() as db:
            return db.exec_driver_sql(query,args).mappings().all()

    def _hits(self, vector, k, with_embeddings):
        columns = "`text`,metadata" + (",embedding AS vec" if with_embeddings else "")
        args = []
        if vector is not None:
            columns += f",COSINE_SIMILARITY(embedding,CAST(%s AS VECF32({self.dimension}))) AS score"
            args.append(json.dumps(vector,allow_nan=False))
        sql=f"SELECT {columns} FROM `{self.table}`"
        if vector is not None:
            sql += " ORDER BY score DESC,chunk_id LIMIT %s"
            args.append(k)
        hits=[]
        for row in self._rows(sql,tuple(args)):
            hit={"text":row["text"],"metadata":json.loads(row["metadata"])}
            if vector is not None: hit["score"]=float(row["score"] or 0)
            if with_embeddings: hit["embedding"]=json.loads(row["vec"])
            hits.append(hit)
        return hits

    async def retrieve(self, embedding, k):
        return await asyncio.to_thread(self._hits,embedding,k,False)

    async def retrieve_ex(self, embedding, k, *, query_text=None, with_embeddings=False):
        hits=await asyncio.to_thread(self._hits,embedding,k,with_embeddings)
        return await self._fuse(hits,query_text,k,with_embeddings)

    async def _hybrid_fetch_all(self, with_embeddings):
        return await asyncio.to_thread(self._hits,None,None,with_embeddings)

    async def _hybrid_version(self):
        rows=await asyncio.to_thread(self._rows, f"SELECT COUNT(*) AS n, "
            f"MAX(CAST(JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.seen_at')) AS SIGNED)) AS newest FROM `{self.table}`")
        return int(rows[0]["n"]),rows[0]["newest"]

    async def _hybrid_count(self):
        return (await self._hybrid_version())[0]

    async def document_chunks(self, document, *, with_embeddings=False):
        columns = "`text`, metadata" + (", embedding" if with_embeddings else "")
        rows = await asyncio.to_thread(
            self._rows, f"SELECT {columns} FROM `{self.table}` WHERE BINARY {self._document_sql} = BINARY %s",
            (document,),
        )
        chunks = []
        for row in rows:
            chunk = {"text": row["text"], "metadata": json.loads(row["metadata"])}
            if with_embeddings:
                chunk["embedding"] = json.loads(row["embedding"])
            chunks.append(chunk)
        return chunks

    async def stats(self):
        rows = await asyncio.to_thread(
            self._rows, f"SELECT COUNT(*) AS chunks, COUNT(DISTINCT BINARY {self._document_sql}) AS documents, "
            f"MAX(CAST(JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.seen_at')) AS SIGNED)) AS newest "
            f"FROM `{self.table}`"
        )
        row, = rows
        result = {"chunks": int(row["chunks"]), "documents": int(row["documents"])}
        if row["newest"]:
            result["last_indexed_at"] = int(row["newest"])
        return result

    async def close(self):
        await self._close_hybrid()
        await asyncio.to_thread(self.engine.dispose)
