"""SQLite-backed chat history for mlx-runner."""

import json
import mo_dbapi as sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).parent / "chats.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    """Create tables if they don't exist."""
    conn = _connect()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS chats (
            id          TEXT PRIMARY KEY,
            title       TEXT NOT NULL DEFAULT 'New Chat',
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
            role        TEXT NOT NULL,
            content     TEXT NOT NULL,
            reasoning   TEXT,
            created_at  TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id);
    """)
    conn.commit()
    conn.close()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Chat CRUD ───────────────────────────────────────────────────────────────

def create_chat(title: str = "New Chat") -> dict[str, Any]:
    """Create a new chat and return it."""
    chat_id = str(uuid.uuid4())
    now = _now_iso()
    conn = _connect()
    conn.execute(
        "INSERT INTO chats (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (chat_id, title, now, now),
    )
    conn.commit()
    conn.close()
    return {"id": chat_id, "title": title, "created_at": now, "updated_at": now}


def list_chats() -> list[dict[str, Any]]:
    """Return all chats ordered by last update (newest first)."""
    conn = _connect()
    rows = conn.execute(
        "SELECT id, title, created_at, updated_at FROM chats ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_chat(chat_id: str) -> dict[str, Any] | None:
    conn = _connect()
    row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_chat(chat_id: str) -> bool:
    conn = _connect()
    cur = conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def update_chat_title(chat_id: str, title: str) -> bool:
    conn = _connect()
    cur = conn.execute(
        "UPDATE chats SET title = ?, updated_at = ? WHERE id = ?",
        (title, _now_iso(), chat_id),
    )
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def _touch_chat(chat_id: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE chats SET updated_at = ? WHERE id = ?", (_now_iso(), chat_id)
    )


# ── Message CRUD ────────────────────────────────────────────────────────────

def add_message(
    chat_id: str,
    role: str,
    content: str,
    reasoning: dict | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    conn = _connect()
    reasoning_json = json.dumps(reasoning) if reasoning else None
    cur = conn.execute(
        "INSERT INTO messages (chat_id, role, content, reasoning, created_at) VALUES (?, ?, ?, ?, ?)",
        (chat_id, role, content, reasoning_json, now),
    )
    _touch_chat(chat_id, conn)
    conn.commit()
    msg_id = cur.lastrowid
    conn.close()
    return {"id": msg_id, "chat_id": chat_id, "role": role, "content": content, "reasoning": reasoning, "created_at": now}


def get_messages(chat_id: str) -> list[dict[str, Any]]:
    """Return all messages for a chat, oldest first."""
    conn = _connect()
    rows = conn.execute(
        "SELECT id, chat_id, role, content, reasoning, created_at FROM messages WHERE chat_id = ? ORDER BY id ASC",
        (chat_id,),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        if d["reasoning"]:
            d["reasoning"] = json.loads(d["reasoning"])
        result.append(d)
    return result


# ── Webfetch analytics ──────────────────────────────────────────────────────

def init_webfetch_table() -> None:
    """Create webfetch_log table if it doesn't exist."""
    conn = _connect()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS webfetch_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            query       TEXT NOT NULL,
            source      TEXT NOT NULL,
            success     INTEGER NOT NULL DEFAULT 1,
            created_at  TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_webfetch_created ON webfetch_log(created_at);
    """)
    conn.commit()
    conn.close()


def log_webfetch(query: str, source: str, success: bool = True) -> None:
    """Record a webfetch execution."""
    conn = _connect()
    conn.execute(
        "INSERT INTO webfetch_log (query, source, success, created_at) VALUES (?, ?, ?, ?)",
        (query, source, 1 if success else 0, _now_iso()),
    )
    conn.commit()
    conn.close()


def get_webfetch_stats(year: int, month: int) -> dict[str, Any]:
    """Return webfetch stats for a given month."""
    # Build date range
    start = f"{year:04d}-{month:02d}-01T00:00:00"
    if month == 12:
        end = f"{year + 1:04d}-01-01T00:00:00"
    else:
        end = f"{year:04d}-{month + 1:02d}-01T00:00:00"

    conn = _connect()
    total = conn.execute(
        "SELECT COUNT(*) FROM webfetch_log WHERE created_at >= ? AND created_at < ?",
        (start, end),
    ).fetchone()[0]

    by_source = {}
    for row in conn.execute(
        "SELECT source, COUNT(*) as cnt FROM webfetch_log "
        "WHERE created_at >= ? AND created_at < ? GROUP BY source ORDER BY cnt DESC",
        (start, end),
    ).fetchall():
        by_source[row["source"]] = row["cnt"]

    # Daily breakdown
    daily = []
    for row in conn.execute(
        "SELECT DATE(created_at) as day, COUNT(*) as cnt FROM webfetch_log "
        "WHERE created_at >= ? AND created_at < ? GROUP BY DATE(created_at) ORDER BY day",
        (start, end),
    ).fetchall():
        daily.append({"date": row["day"], "count": row["cnt"]})

    conn.close()
    return {"total": total, "by_source": by_source, "daily": daily}


def auto_title(chat_id: str) -> str | None:
    """Generate a title from the first user message (first ~60 chars). Returns the new title or None."""
    conn = _connect()
    row = conn.execute(
        "SELECT content FROM messages WHERE chat_id = ? AND role = 'user' ORDER BY id ASC LIMIT 1",
        (chat_id,),
    ).fetchone()
    if not row:
        conn.close()
        return None
    content = row["content"].strip()
    # Take first line, truncate to 60 chars
    first_line = content.split("\n")[0].strip()
    title = first_line[:60] + ("…" if len(first_line) > 60 else "")
    conn.execute(
        "UPDATE chats SET title = ?, updated_at = ? WHERE id = ?",
        (title, _now_iso(), chat_id),
    )
    conn.commit()
    conn.close()
    return title
