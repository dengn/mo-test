"""MatrixOne exact cosine search for LightRAG's entity, relation, and chunk vectors."""

import asyncio
import hashlib
import json
import os
import time
from dataclasses import dataclass

import numpy as np

from lightrag.base import BaseVectorStorage
from lightrag.constants import DEFAULT_QUERY_PRIORITY
from lightrag.utils import compute_mdhash_id, validate_workspace


@dataclass
class MatrixOneVectorStorage(BaseVectorStorage):
    def __post_init__(self):
        self._validate_embedding_func()
        validate_workspace(self.workspace)
        self._engine = None
        self._dim = int(self.embedding_func.embedding_dim)
        if not 1 <= self._dim <= 65535:
            raise ValueError("Invalid MatrixOne embedding dimension")
        name = [self.workspace, self.namespace, self.embedding_func.model_name, self._dim]
        self._table = "rag_vec_" + hashlib.sha256(json.dumps(name).encode()).hexdigest()[:40]
        self.cosine_better_than_threshold = self.global_config["vector_db_storage_cls_kwargs"][
            "cosine_better_than_threshold"
        ]

    async def initialize(self):
        from sqlalchemy import create_engine

        if self._engine is None:
            self._engine = create_engine(os.environ["MATRIXONE_VECTOR_URL"], pool_pre_ping=True)

        def create():
            with self._engine.begin() as conn:
                if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                    raise ValueError("MATRIXONE_VECTOR_URL must point to MatrixOne")
                conn.exec_driver_sql(
                    f"CREATE TABLE IF NOT EXISTS {self._table} ("
                    "key_hash BINARY(32) PRIMARY KEY, record_id TEXT NOT NULL, "
                    "metadata_json LONGTEXT NOT NULL, src TEXT, tgt TEXT, "
                    f"embedding VECF32({self._dim}) NOT NULL)"
                )
        await asyncio.to_thread(create)

    async def finalize(self):
        if self._engine is not None:
            await asyncio.to_thread(self._engine.dispose)
            self._engine = None

    async def _execute(self, sql, params=(), *, many=False):
        def issue():
            with self._engine.begin() as conn:
                res = conn.exec_driver_sql(sql, params if many else tuple(params))
                return res.fetchall() if res.returns_rows else []
        return await asyncio.to_thread(issue)

    @staticmethod
    def _key(identifier):
        return hashlib.sha256(identifier.encode("utf-8")).digest()

    def _vector(self, value):
        vec = np.asarray(value, dtype=np.float32)
        if vec.shape != (self._dim,) or not np.all(np.isfinite(vec)):
            raise ValueError("Embedding shape or value is invalid")
        return json.dumps(vec.tolist(), separators=(",", ":"))

    async def upsert(self, data):
        if not data:
            return
        # Embed in the model's configured batch size, then commit the request atomically.
        batch = self.global_config["embedding_batch_num"]
        items = list(data.items())
        rows = []
        created = int(time.time())
        for start in range(0, len(items), batch):
            part = items[start:start + batch]
            embeddings = await self.embedding_func([row["content"] for _, row in part], context="document")
            for (key, row), vec in zip(part, embeddings, strict=True):
                metadata = {k: v for k, v in row.items() if k in self.meta_fields}
                metadata.update(__id__=key, __created_at__=created)
                rows.append((self._key(key), key, json.dumps(metadata), metadata.get("src_id"), metadata.get("tgt_id"), self._vector(vec)))
        await self._execute(
            f"INSERT INTO {self._table} (key_hash,record_id,metadata_json,src,tgt,embedding) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "record_id=VALUES(record_id),metadata_json=VALUES(metadata_json),"
            "src=VALUES(src),tgt=VALUES(tgt),embedding=VALUES(embedding)",
            rows, many=True,
        )

    @staticmethod
    def _public(encoded):
        meta = json.loads(encoded)
        return {**meta,"id":meta["__id__"],"created_at":meta["__created_at__"]}

    async def query(self, query, top_k, query_embedding=None):
        if top_k <= 0:
            return []
        if query_embedding is None:
            query_embedding = (await self.embedding_func([query], context="query", _priority=DEFAULT_QUERY_PRIORITY))[0]
        rows = await self._execute(
            f"SELECT metadata_json,score FROM (SELECT metadata_json,record_id,"
            f"cosine_similarity(embedding,CAST(%s AS VECF32({self._dim}))) AS score FROM {self._table}) ranked "
            "WHERE score >= %s ORDER BY score DESC,record_id LIMIT %s",
            (self._vector(query_embedding), self.cosine_better_than_threshold, int(top_k)),
        )
        return [{**self._public(meta),"__metrics__":score,"distance":score} for meta, score in rows]

    async def _fetch(self, ids, field):
        results = {}
        for start in range(0, len(ids), 256):
            part = ids[start:start + 256]
            placeholders = ",".join("%s" for _ in part)
            rows = await self._execute(f"SELECT record_id,{field} FROM {self._table} WHERE key_hash IN ({placeholders})", [self._key(i) for i in part])
            results.update(rows)
        return results

    async def get_by_id(self, id):
        return (await self.get_by_ids_strict([id]))[0]

    async def get_by_ids_strict(self, ids):
        meta = await self._fetch(ids, "metadata_json")
        return [self._public(meta[i]) if i in meta else None for i in ids]

    async def get_by_ids(self, ids):
        return await self.get_by_ids_strict(ids)

    async def get_vectors_by_ids(self, ids):
        values = await self._fetch(ids, "embedding")
        return {k:json.loads(v) for k,v in values.items()}

    async def get_exact_count(self):
        return (await self._execute(f"SELECT COUNT(*) FROM {self._table}"))[0][0]

    async def is_empty(self):
        return (await self.get_exact_count()) == 0

    async def delete(self, ids):
        if not ids:
            return
        await self._execute(f"DELETE FROM {self._table} WHERE key_hash=%s", [(self._key(k),) for k in ids], many=True)

    async def delete_entity(self, entity_name):
        await self.delete([compute_mdhash_id(entity_name,prefix="ent-")])

    async def delete_entity_relation(self, entity_name):
        await self._execute(f"DELETE FROM {self._table} WHERE src=%s OR tgt=%s",(entity_name,entity_name))

    async def index_done_callback(self):
        return True

    async def drop(self):
        await self._execute(f"DELETE FROM {self._table}")
        return {"status":"success","message":"namespace cleared"}
