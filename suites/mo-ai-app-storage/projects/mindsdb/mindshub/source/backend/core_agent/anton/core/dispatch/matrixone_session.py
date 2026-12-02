"""MatrixOne implementation of the Anton dispatcher inbox and outbox."""
import json
from datetime import datetime, timezone

from sqlalchemy import create_engine

from .session_store import SQLiteSessionStore, StoredMessage


class MatrixOneSessionStore:
    def __init__(self, url, session_key):
        self.engine=create_engine(url,pool_pre_ping=True)
        self.session_key=session_key
        with self.engine.begin() as conn:
            for name in ("messages_in","messages_out"):
                conn.exec_driver_sql(
                    f"CREATE TABLE IF NOT EXISTS {name} (rowid BIGINT AUTO_INCREMENT PRIMARY KEY,"
                    " session_key VARCHAR(512) NOT NULL, kind VARCHAR(128) NOT NULL, content JSON NOT NULL,"
                    " stamp VARCHAR(48) NOT NULL, delivered BOOLEAN NOT NULL DEFAULT FALSE,"
                    " INDEX pending_messages (session_key,delivered,rowid))"
                )

    def append(self,direction,kind,content):
        table=SQLiteSessionStore._table(direction)
        with self.engine.begin() as conn:
            result=conn.exec_driver_sql(
                f"INSERT INTO {table}(session_key,kind,content,stamp) VALUES (%s,%s,%s,%s)",
                (self.session_key,kind,json.dumps(content,ensure_ascii=False),datetime.now(timezone.utc).isoformat()),
            )
            return int(result.lastrowid)

    def read_undelivered(self,direction):
        table=SQLiteSessionStore._table(direction)
        with self.engine.connect() as conn:
            rows=conn.exec_driver_sql(
                f"SELECT rowid,kind,content,stamp,delivered FROM {table} "
                "WHERE session_key=%s AND delivered=FALSE ORDER BY rowid",
                (self.session_key,),
            ).all()
        return [StoredMessage(r.rowid,direction,r.kind,json.loads(r.content),datetime.fromisoformat(r.stamp),bool(r.delivered)) for r in rows]

    def mark_delivered(self,rowid,direction):
        table=SQLiteSessionStore._table(direction)
        with self.engine.begin() as conn:
            conn.exec_driver_sql(f"UPDATE {table} SET delivered=TRUE WHERE session_key=%s AND rowid=%s",(self.session_key,rowid))

    def close(self):
        self.engine.dispose()
