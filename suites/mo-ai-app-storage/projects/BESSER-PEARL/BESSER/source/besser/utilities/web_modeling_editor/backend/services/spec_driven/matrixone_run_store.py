"""MatrixOne persistence for a single durable generation worker and its SSE subscribers."""
import threading
from urllib.parse import unquote, urlsplit

import pymysql

from .run_manager import SqliteRunEventStore


class _Connection:
    def __init__(self, url):
        uri = urlsplit(url)
        self.db = pymysql.connect(
            host=uri.hostname, port=uri.port or 6001, user=unquote(uri.username or ""),
            password=unquote(uri.password or ""), database=unquote(uri.path.lstrip("/")),
            charset="utf8mb4", binary_prefix=True, autocommit=True,
            cursorclass=pymysql.cursors.DictCursor,
        )

    def __enter__(self):
        self.db.begin()
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is None:
            self.db.commit()
        else:
            self.db.rollback()

    def execute(self, sql, params=()):
        cursor = self.db.cursor()
        cursor.execute(sql.replace("?", "%s"), params)
        return cursor

    def close(self):
        self.db.close()


class MatrixOneRunEventStore(SqliteRunEventStore):
    def __init__(self, url, *, has_checkpoint=None):
        self._lock = threading.RLock()
        self._conn = _Connection(url)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS spec_runs (
                run_id VARCHAR(255) PRIMARY KEY, status VARCHAR(32) NOT NULL,
                created_at DOUBLE NOT NULL, updated_at DOUBLE NOT NULL,
                last_sequence BIGINT NOT NULL DEFAULT 0, terminal_event VARCHAR(64), error TEXT,
                subscriber_count INTEGER NOT NULL DEFAULT 0, last_subscriber_at DOUBLE,
                disconnected_at DOUBLE, abandonment_requested_at DOUBLE,
                resume_available INTEGER NOT NULL DEFAULT 0, events_swept_at DOUBLE,
                INDEX idx_spec_runs_updated_at(updated_at)
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS spec_run_events (
                run_id VARCHAR(255) NOT NULL, sequence BIGINT NOT NULL,
                event_type VARCHAR(64) NOT NULL, frame BLOB NOT NULL,
                payload_json TEXT NOT NULL, created_at DOUBLE NOT NULL,
                PRIMARY KEY(run_id, sequence),
                FOREIGN KEY (run_id) REFERENCES spec_runs(run_id) ON DELETE CASCADE
            )
        """)
        self._recover_interrupted(has_checkpoint)
