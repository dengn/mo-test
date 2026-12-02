"""Transactional MatrixOne storage for Graphiti's ingestion scheduler."""
import asyncio
import time
from contextlib import closing

from .sqlite_state_store import SQLiteIngestionStateStore

_TABLES = (
    "CREATE TABLE IF NOT EXISTS graphiti_ingest_guard (id INT PRIMARY KEY, generation BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS graphiti_ingest_group (group_id VARCHAR(4096) PRIMARY KEY, "
    "next_seq BIGINT NOT NULL, watermark BIGINT NOT NULL, admit_seq BIGINT)",
    "CREATE TABLE IF NOT EXISTS graphiti_ingest_unit (group_id VARCHAR(4096) NOT NULL, seq BIGINT NOT NULL, "
    "unit_id VARCHAR(4096) NOT NULL, status VARCHAR(64) NOT NULL, snapshot_seq BIGINT, started_at DOUBLE, "
    "ended_at DOUBLE, fence BIGINT NOT NULL DEFAULT 0, deadline DOUBLE NOT NULL, fail_reason LONGTEXT, "
    "payload LONGBLOB, PRIMARY KEY(group_id,seq), INDEX graphiti_ingest_unit_by_unit_id(group_id,unit_id,seq))",
    "CREATE TABLE IF NOT EXISTS graphiti_ingest_enrich (group_id VARCHAR(4096) NOT NULL, "
    "node_uuid VARCHAR(4096) NOT NULL, seq BIGINT NOT NULL, insertion_id BIGINT AUTO_INCREMENT PRIMARY KEY, "
    "UNIQUE KEY graphiti_ingest_enrich_key(group_id,node_uuid,seq))",
)

class _SchedulerQueries:
    """Bind the common state machine's positional parameters using the MySQL wire driver."""
    def __init__(self, cursor):
        self.cursor = cursor

    def execute(self, query, args=()):
        self.cursor.execute(query.replace("e.rowid", "e.insertion_id").replace("INSERT OR IGNORE INTO", "INSERT IGNORE INTO").replace("?", "%s"), args)
        return self.cursor

    def executemany(self, query, args):
        self.cursor.executemany(query.replace("INSERT OR IGNORE INTO", "INSERT IGNORE INTO").replace("?", "%s"), args)
        return self.cursor

class MatrixOneIngestionStateStore(SQLiteIngestionStateStore):
    """A dedicated database serializes state-machine transactions across scheduler processes."""
    def __init__(self, url, clock=time.time):
        import pymysql
        from sqlalchemy import create_engine
        self._clock = clock
        self.engine = create_engine(url, pool_pre_ping=True)
        self._cursor_type = pymysql.cursors.DictCursor
        with self.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for ddl in _TABLES:
                conn.exec_driver_sql(ddl)
            conn.exec_driver_sql("INSERT IGNORE INTO graphiti_ingest_guard VALUES (1,0)")

    def _run_sync(self, operation):
        with closing(self.engine.raw_connection()) as db:
            try:
                with db.cursor(self._cursor_type) as cursor:
                    cursor.execute("UPDATE graphiti_ingest_guard SET generation=generation+1 WHERE id=1")
                    result = operation(_SchedulerQueries(cursor))
                db.commit()
                return result
            except BaseException:
                db.rollback()
                raise

    async def close(self):
        await asyncio.to_thread(self.engine.dispose)
