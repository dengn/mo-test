"""MatrixOne backend for the idempotency ledger used by Lumina's local tools."""
from datetime import datetime,timedelta,timezone
from functools import lru_cache

from sqlalchemy import create_engine

@lru_cache(maxsize=4)
def engine(url):
    db=create_engine(url,pool_pre_ping=True)
    with db.begin() as conn:
        if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
            raise ValueError("Expected a MatrixOne ledger")
        conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS ledger (request_id VARCHAR(255) PRIMARY KEY,result LONGTEXT NOT NULL,created_at DATETIME(6) NOT NULL)")
    return db

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

def check(url,key,ttl_hours):
    with engine(url).connect() as conn:
        return conn.exec_driver_sql("SELECT result FROM ledger WHERE request_id=%s AND created_at>=%s",(key,now()-timedelta(hours=ttl_hours))).scalar_one_or_none()

def record(url,key,result):
    with engine(url).begin() as conn:
        conn.exec_driver_sql("INSERT INTO ledger VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE result=VALUES(result),created_at=VALUES(created_at)",(key,result,now()))

def claim(url,key,ttl_hours):
    with engine(url).begin() as conn:
        timestamp=now()
        conn.exec_driver_sql("DELETE FROM ledger WHERE request_id=%s AND created_at<=%s",(key,timestamp-timedelta(hours=ttl_hours)))
        inserted=conn.exec_driver_sql("INSERT IGNORE INTO ledger VALUES(%s,%s,%s)",(key,"claimed",timestamp))
        return inserted.rowcount==1

def release(url,key):
    with engine(url).begin() as conn:
        conn.exec_driver_sql("DELETE FROM ledger WHERE request_id=%s",(key,))
