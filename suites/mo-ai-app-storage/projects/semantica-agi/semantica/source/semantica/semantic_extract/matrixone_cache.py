"""MatrixOne persistence for the extraction cache's existing public API."""
import logging
import time

from sqlalchemy import create_engine

from .cache import CacheBackend, NAMESPACES, _cache_deserialize, _cache_serialize

log = logging.getLogger(__name__)

class MatrixOneCacheBackend(CacheBackend):
    def __init__(self, url, max_size=1000):
        self.max_size = max_size
        self.engine = create_engine(url, pool_pre_ping=True)
        with self.engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("Expected MatrixOne for the extraction cache")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS extraction_namespaces (ns VARCHAR(64) PRIMARY KEY)")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS extraction_cache (ns VARCHAR(64), cache_key CHAR(64), payload LONGBLOB NOT NULL, expires DOUBLE, accessed DOUBLE NOT NULL, PRIMARY KEY(ns,cache_key))")
            for ns in NAMESPACES:
                conn.exec_driver_sql("INSERT INTO extraction_namespaces VALUES (%s) ON DUPLICATE KEY UPDATE ns=VALUES(ns)",(ns,))

    def get(self, namespace, key):
        fields = (namespace, key)
        now = time.time()
        with self.engine.begin() as conn:
            row = conn.exec_driver_sql("SELECT payload,expires FROM extraction_cache WHERE ns=%s AND cache_key=%s FOR UPDATE",fields).first()
            if row is None:
                return None
            if row.expires is None or row.expires > now:
                try:
                    value = _cache_deserialize(row.payload)
                except (ValueError, TypeError, UnicodeError):
                    log.warning("Invalid extraction cache payload")
                else:
                    conn.exec_driver_sql("UPDATE extraction_cache SET accessed=%s WHERE ns=%s AND cache_key=%s",(now,*fields))
                    return value
            conn.exec_driver_sql("DELETE FROM extraction_cache WHERE ns=%s AND cache_key=%s",fields)
            return None

    def set(self, namespace, key, value, ttl):
        try:
            payload = _cache_serialize(value)
        except (ValueError, TypeError):
            log.warning("Could not serialize extraction result")
            return
        now = time.time()
        expires = None if ttl is None else now+ttl
        with self.engine.begin() as conn:
            conn.exec_driver_sql("SELECT ns FROM extraction_namespaces WHERE ns=%s FOR UPDATE",(namespace,)).one()
            conn.exec_driver_sql("INSERT INTO extraction_cache VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE payload=VALUES(payload),expires=VALUES(expires),accessed=VALUES(accessed)", (namespace,key,payload,expires,now))
            n = conn.exec_driver_sql("SELECT count(*) FROM extraction_cache WHERE ns=%s",(namespace,)).scalar_one()
            if n > self.max_size:
                stale = conn.exec_driver_sql("SELECT cache_key FROM extraction_cache WHERE ns=%s ORDER BY accessed,cache_key LIMIT %s",(namespace,n-self.max_size)).scalars().all()
                for old_key in stale:
                    conn.exec_driver_sql("DELETE FROM extraction_cache WHERE ns=%s AND cache_key=%s",(namespace,old_key))

    def clear(self, namespace=None):
        with self.engine.begin() as conn:
            if namespace is None:
                conn.exec_driver_sql("DELETE FROM extraction_cache")
            else:
                conn.exec_driver_sql("DELETE FROM extraction_cache WHERE ns=%s",(namespace,))

    def stats(self, namespace):
        with self.engine.connect() as conn:
            size = conn.exec_driver_sql("SELECT count(*) FROM extraction_cache WHERE ns=%s",(namespace,)).scalar_one()
        return {"size":size,"max_size":self.max_size}

    def close(self):
        self.engine.dispose()
