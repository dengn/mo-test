"""MatrixOne persistent tier for Weave's trace response cache."""
from hashlib import sha256
from sqlalchemy import create_engine

class MatrixOneCache:
    def __init__(self,url,limit):
        self.engine=create_engine(url,pool_pre_ping=True)
        self.limit=limit
        with self.engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():raise ValueError("Expected a MatrixOne trace cache")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS weave_trace_cache(digest CHAR(64) PRIMARY KEY, cache_key LONGTEXT NOT NULL, byte_value LONGBLOB NOT NULL, is_text BOOLEAN NOT NULL, write_order BIGINT NOT NULL)")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS weave_trace_cache_state(id INT PRIMARY KEY,seq BIGINT NOT NULL)")
            conn.exec_driver_sql("INSERT INTO weave_trace_cache_state VALUES(1,0) ON DUPLICATE KEY UPDATE id=VALUES(id)")

    def get(self,key):
        digest=sha256(key.encode()).hexdigest()
        with self.engine.connect() as c:
            row=c.exec_driver_sql("SELECT cache_key,byte_value,is_text FROM weave_trace_cache WHERE digest=%s",(digest,)).first()
        if row is None or row[0]!=key:return None
        return row[1].decode() if row[2] else bytes(row[1])

    def put(self,key,value):
        digest=sha256(key.encode()).hexdigest()
        is_text=isinstance(value,str)
        data=value.encode() if is_text else value
        with self.engine.begin() as c:
            seq=c.exec_driver_sql("SELECT seq FROM weave_trace_cache_state WHERE id=1 FOR UPDATE").scalar_one()+1
            c.exec_driver_sql("UPDATE weave_trace_cache_state SET seq=%s WHERE id=1",(seq,))
            c.exec_driver_sql("INSERT INTO weave_trace_cache VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE cache_key=VALUES(cache_key),byte_value=VALUES(byte_value),is_text=VALUES(is_text),write_order=VALUES(write_order)",(digest,key,data,is_text,seq))
            size=c.exec_driver_sql("SELECT SUM(OCTET_LENGTH(byte_value)+OCTET_LENGTH(cache_key)) FROM weave_trace_cache").scalar_one()
            if size>self.limit:
                for old,n in c.exec_driver_sql("SELECT digest,OCTET_LENGTH(byte_value)+OCTET_LENGTH(cache_key) FROM weave_trace_cache ORDER BY write_order").all():
                    c.exec_driver_sql("DELETE FROM weave_trace_cache WHERE digest=%s",(old,))
                    size-=n
                    if size<=self.limit:break

    def delete(self,key):
        with self.engine.begin() as c:
            c.exec_driver_sql("DELETE FROM weave_trace_cache WHERE digest=%s AND cache_key=%s",(sha256(key.encode()).hexdigest(),key))

    def keys(self):
        with self.engine.connect() as c:return set(c.exec_driver_sql("SELECT cache_key FROM weave_trace_cache").scalars())

    def __contains__(self,key):
        return self.get(key) is not None

    def close(self):
        self.engine.dispose()
