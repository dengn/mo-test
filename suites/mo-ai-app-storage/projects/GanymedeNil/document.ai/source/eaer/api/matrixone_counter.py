"""MatrixOne counter shared by EAER query and upload workers."""
from datetime import timedelta, timezone
from functools import lru_cache
from sqlalchemy import create_engine

@lru_cache(maxsize=8)
def counter_engine(url):
    engine=create_engine(url,pool_pre_ping=True)
    with engine.begin() as db:
        db.exec_driver_sql("""
            CREATE TABLE IF NOT EXISTS rate_limit_counter (
                subject VARCHAR(512) NOT NULL, kind VARCHAR(16) NOT NULL,
                window_start DATETIME NOT NULL, count BIGINT NOT NULL,
                PRIMARY KEY(subject,kind,window_start)
            )
        """)
    return engine

def increment(url, subject, kind, window):
    if kind not in ("upload","query"):
        raise ValueError("Unknown rate limit kind")
    if window.tzinfo is not None:
        window=window.astimezone(timezone.utc).replace(tzinfo=None)
    params=(subject,kind,window)
    with counter_engine(url).begin() as db:
        db.exec_driver_sql(
            "INSERT INTO rate_limit_counter (subject,kind,window_start,count) VALUES(%s,%s,%s,1) "
            "ON DUPLICATE KEY UPDATE count=count+1", params)
        count=db.exec_driver_sql(
            "SELECT count FROM rate_limit_counter WHERE subject=%s AND kind=%s AND window_start=%s",
            params).scalar_one()
        if count==1:
            db.exec_driver_sql("DELETE FROM rate_limit_counter WHERE subject=%s AND window_start<%s",
                               (subject,window-timedelta(hours=1)))
        return count
