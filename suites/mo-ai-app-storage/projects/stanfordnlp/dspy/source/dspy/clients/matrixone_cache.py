"""Persistent DSPy LM response cache using MatrixOne and DSPy's restricted serialization."""
import io
from sqlalchemy import create_engine
from .disk_serialization import _ArrayPickler, _restricted_load


class MatrixOneCache:
    def __init__(self, url, size_limit, allowed):
        self.engine=create_engine(url, pool_pre_ping=True)
        self.size_limit=size_limit
        self.allowed=allowed
        with self.engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("The LM cache requires MatrixOne")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS dspy_cache (cache_key CHAR(64) PRIMARY KEY, payload LONGBLOB NOT NULL, ordering BIGINT NOT NULL)")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS dspy_cache_state (slot INT PRIMARY KEY, revision BIGINT NOT NULL)")
            conn.exec_driver_sql("INSERT INTO dspy_cache_state VALUES (1,0) ON DUPLICATE KEY UPDATE slot=VALUES(slot)")

    def __contains__(self,key):
        with self.engine.connect() as conn:
            return conn.exec_driver_sql("SELECT 1 FROM dspy_cache WHERE cache_key=%s",(key,)).first() is not None

    def get(self,key):
        with self.engine.connect() as conn:
            blob=conn.exec_driver_sql("SELECT payload FROM dspy_cache WHERE cache_key=%s",(key,)).scalar()
        return _restricted_load(io.BytesIO(blob),self.allowed) if blob is not None else None

    def set(self,key,value):
        buffer=io.BytesIO()
        _ArrayPickler(buffer,protocol=5).dump(value)
        payload=buffer.getvalue()
        with self.engine.begin() as conn:
            revision=conn.exec_driver_sql("SELECT revision FROM dspy_cache_state WHERE slot=1 FOR UPDATE").scalar_one()+1
            conn.exec_driver_sql("UPDATE dspy_cache_state SET revision=%s WHERE slot=1",(revision,))
            conn.exec_driver_sql("INSERT INTO dspy_cache VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE payload=VALUES(payload),ordering=VALUES(ordering)",(key,payload,revision))
            if self.size_limit is not None:
                rows=conn.exec_driver_sql("SELECT cache_key,OCTET_LENGTH(payload) FROM dspy_cache ORDER BY ordering DESC").all()
                total=0
                for cache_key,nbytes in rows:
                    total+=nbytes
                    if total>self.size_limit:
                        conn.exec_driver_sql("DELETE FROM dspy_cache WHERE cache_key=%s",(cache_key,))

    def delete(self,key):
        with self.engine.begin() as conn:
            return conn.exec_driver_sql("DELETE FROM dspy_cache WHERE cache_key=%s",(key,)).rowcount>0

    def close(self):
        self.engine.dispose()
