"""MatrixOne persistence for provisional and committed gateway event IDs."""
from contextlib import contextmanager
import logging
from typing import Any, Iterator
from urllib.parse import unquote, urlsplit
from uuid import uuid4

import pymysql

log = logging.getLogger("gateway")

class MatrixOneHandledEventRepository:
    def __init__(self, dsn: str) -> None:
        parsed=urlsplit(dsn)
        self.params=dict(host=parsed.hostname,port=parsed.port or 6001,user=unquote(parsed.username or ""),
                         password=unquote(parsed.password or ""),database=unquote(parsed.path[1:]),charset="utf8mb4")
        with self.transaction() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS slack_handled_events (
                event_id VARCHAR(255) PRIMARY KEY, handled_at DATETIME(6) NOT NULL,
                committed BOOLEAN NOT NULL DEFAULT FALSE, owner_nonce CHAR(32) NOT NULL,
                INDEX slack_handled_events_time (handled_at))""")

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        with pymysql.connect(**self.params) as conn:
            try:
                with conn.cursor() as cur:yield cur
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def claim(self, event_id: str) -> bool:
        """Admit a new or abandoned event, and refuse every other duplicate."""
        from .repository import ABANDONED_CLAIM_SECONDS, RETENTION_MINUTES
        nonce=uuid4().hex
        try:
            with self.transaction() as cur:
                cur.execute("DELETE FROM slack_handled_events WHERE handled_at < DATE_SUB(UTC_TIMESTAMP(6), INTERVAL %s MINUTE)",(RETENTION_MINUTES,))
                cur.execute("""INSERT INTO slack_handled_events(event_id,handled_at,committed,owner_nonce)
                    VALUES (%s,UTC_TIMESTAMP(6),FALSE,%s)
                    ON DUPLICATE KEY UPDATE owner_nonce=IF(committed=FALSE AND handled_at<DATE_SUB(UTC_TIMESTAMP(6),INTERVAL %s SECOND),VALUES(owner_nonce),owner_nonce),
                    handled_at=IF(owner_nonce=VALUES(owner_nonce),VALUES(handled_at),handled_at)""",(event_id,nonce,ABANDONED_CLAIM_SECONDS))
                cur.execute("SELECT owner_nonce FROM slack_handled_events WHERE event_id=%s",(event_id,))
                return cur.fetchone()[0]==nonce
        except pymysql.MySQLError:
            log.warning("Could not check handled event; admitting delivery",exc_info=True)
            return True

    def release(self, event_id: str) -> bool:
        """Remove only a provisional event claim."""
        try:
            with self.transaction() as cur:cur.execute("DELETE FROM slack_handled_events WHERE event_id=%s AND committed=FALSE",(event_id,))
            return True
        except pymysql.MySQLError:
            log.warning("Could not release handled event",exc_info=True)
            return False

    def confirm(self, event_id: str) -> bool:
        """Mark an existing claim as committed."""
        try:
            with self.transaction() as cur:cur.execute("UPDATE slack_handled_events SET handled_at=UTC_TIMESTAMP(6),committed=TRUE WHERE event_id=%s",(event_id,))
            return True
        except pymysql.MySQLError:
            log.warning("Could not confirm handled event",exc_info=True)
            return False
