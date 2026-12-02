"""MatrixOne storage for the gateway's usage events and monthly quotas."""
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor
from sqlalchemy.engine import make_url

from .usage_store import SQLiteUsageStore

class _UsageConnection:
    def __init__(self, cursor):
        self.cursor = cursor

    def execute(self, sql, args=()):
        # All statements here originate from SQLiteUsageStore. User input is bound separately.
        self.cursor.execute(sql.replace("?", "%s"), args)
        return self.cursor

class MatrixOneUsageStore(SQLiteUsageStore):
    quota_conflict = """ON DUPLICATE KEY UPDATE
        monthly_token_quota=VALUES(monthly_token_quota), enabled=VALUES(enabled),
        updated_at=VALUES(updated_at)"""

    def __init__(self, url):
        self.url = make_url(url)
        self._init_db()

    @contextmanager
    def _connect(self):
        with pymysql.connect(host=self.url.host, port=self.url.port or 6001, user=self.url.username,
                             password=self.url.password, database=self.url.database,
                             cursorclass=DictCursor, charset="utf8mb4") as conn:
            with conn.cursor() as cursor:
                yield _UsageConnection(cursor)
            conn.commit()

    def _init_db(self):
        with self._connect() as conn:
            response=conn.execute("SELECT VERSION() AS version").fetchone()
            if "matrixone" not in response["version"].lower():
                raise ValueError("Expected MatrixOne for usage storage")
            conn.execute("""CREATE TABLE IF NOT EXISTS usage_events (
                id CHAR(32) PRIMARY KEY, ts_s DOUBLE NOT NULL, month CHAR(7) NOT NULL,
                tenant_id VARCHAR(255) NOT NULL, workspace_id VARCHAR(255) NOT NULL, user_id VARCHAR(255) NOT NULL,
                agent_id VARCHAR(255) NOT NULL, model TEXT NOT NULL, input_tokens BIGINT NOT NULL,
                output_tokens BIGINT NOT NULL, total_tokens BIGINT NOT NULL, status VARCHAR(64) NOT NULL, trace_id TEXT,
                INDEX idx_scope_month(tenant_id,workspace_id,user_id,month),
                INDEX idx_tenant_month(tenant_id,month,workspace_id,user_id))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS usage_quotas (
                tenant_id VARCHAR(255), workspace_id VARCHAR(255), user_id VARCHAR(255),
                monthly_token_quota BIGINT NOT NULL, enabled INT NOT NULL,updated_at BIGINT NOT NULL,
                PRIMARY KEY(tenant_id,workspace_id,user_id))""")
