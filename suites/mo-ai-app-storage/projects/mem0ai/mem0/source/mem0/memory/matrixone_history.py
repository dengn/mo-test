"""MatrixOne memory change history and bounded conversational context."""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import create_engine, text

_HISTORY_FIELDS = ("memory_id", "old_memory", "new_memory", "event", "created_at", "updated_at", "is_deleted", "actor_id", "role")

class MatrixOneHistoryManager:
    def __init__(self, url):
        self.engine = create_engine(url, pool_pre_ping=True)
        with self.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("""CREATE TABLE IF NOT EXISTS mem0_history (
                id CHAR(36) PRIMARY KEY, memory_id VARCHAR(1024), old_memory LONGTEXT, new_memory LONGTEXT,
                event VARCHAR(64), created_at VARCHAR(96), updated_at VARCHAR(96), is_deleted BOOLEAN,
                actor_id VARCHAR(1024), role VARCHAR(128), INDEX mem0_history_memory_id(memory_id))"""))
            conn.execute(text("""CREATE TABLE IF NOT EXISTS mem0_messages (
                seq BIGINT AUTO_INCREMENT PRIMARY KEY, session_scope VARCHAR(2048), role VARCHAR(128),
                content LONGTEXT, name VARCHAR(1024), created_at VARCHAR(96), INDEX mem0_messages_scope(session_scope))"""))
            conn.execute(text("""CREATE TABLE IF NOT EXISTS mem0_message_scopes (
                session_scope VARCHAR(2048) PRIMARY KEY, revision BIGINT NOT NULL)"""))

    def add_history(self, memory_id, old_memory, new_memory, event, *, created_at=None, updated_at=None,
                    is_deleted=0, actor_id=None, role=None):
        row = dict(memory_id=memory_id, old_memory=old_memory, new_memory=new_memory, event=event,
                   created_at=created_at, updated_at=updated_at, is_deleted=is_deleted, actor_id=actor_id, role=role)
        self.batch_add_history([row])

    def batch_add_history(self, records):
        if not records:
            return
        values = []
        for record in records:
            values.append({**{k: record.get(k) for k in _HISTORY_FIELDS}, "id": str(uuid4()),
                           "is_deleted": bool(record.get("is_deleted", 0))})
        columns = ("id",) + _HISTORY_FIELDS
        sql = text(f"INSERT INTO mem0_history ({', '.join(columns)}) VALUES ({', '.join(':'+k for k in columns)})")
        with self.engine.begin() as conn:
            conn.execute(sql, values)

    def get_history(self, memory_id):
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT id, memory_id, old_memory, new_memory, event, created_at, updated_at, "
                                     "is_deleted, actor_id, role FROM mem0_history WHERE memory_id=:memory_id "
                                     "ORDER BY created_at, updated_at, id"), {"memory_id":memory_id})
            return [{**r, "is_deleted": bool(r["is_deleted"])} for r in rows.mappings()]

    def save_messages(self, messages, session_scope):
        if not messages:
            return
        now = datetime.now(timezone.utc).isoformat()
        entries = [dict(scope=session_scope, role=m.get("role"), content=m.get("content"),
                        name=m.get("name"), created_at=now) for m in messages]
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO mem0_message_scopes (session_scope, revision) VALUES (:scope, 1) "
                              "ON DUPLICATE KEY UPDATE revision=revision+1"), {"scope":session_scope})
            conn.execute(text("INSERT INTO mem0_messages (session_scope, role, content, name, created_at) "
                              "VALUES (:scope, :role, :content, :name, :created_at)"), entries)
            cutoff = conn.execute(text("SELECT seq FROM mem0_messages WHERE session_scope=:scope "
                                       "ORDER BY seq DESC LIMIT 1 OFFSET 9"), {"scope":session_scope}).scalar()
            if cutoff is not None:
                conn.execute(text("DELETE FROM mem0_messages WHERE session_scope=:scope AND seq<:cutoff"),
                             {"scope":session_scope,"cutoff":cutoff})

    def get_last_messages(self, session_scope, limit=10):
        if limit < 0:
            limit = 10
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT role, content, name, created_at FROM mem0_messages WHERE "
                                     "session_scope=:scope ORDER BY seq DESC LIMIT :n"), {"scope":session_scope,"n":limit})
            return list(reversed([dict(r) for r in rows.mappings()]))

    def reset(self):
        with self.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for table in ("mem0_messages", "mem0_message_scopes", "mem0_history"):
                conn.execute(text(f"DROP TABLE IF EXISTS {table}"))

    def close(self):
        self.engine.dispose()
