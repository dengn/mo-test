"""Durable execution storage for a bounded deployment, with a single commit per reducer call."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections import deque
from dataclasses import asdict
from functools import wraps
from urllib.parse import unquote, urlsplit

import pymysql

from hayhooks.durable.engine import ExecutionControl, ExecutionStatus, PayloadKind, ProgressEvent
from hayhooks.durable.store import MemoryExecutionStore, StoreConfig, StreamChunk


def _encode(data):
    return base64.b64encode(data).decode("ascii")


def _decode(data):
    return base64.b64decode(data, validate=True)


def _snapshot(store):
    return {
        "version": 1,
        "controls": {k: asdict(v) for k, v in store._controls.items()},
        "payloads": {k: {p.value: _encode(v) for p, v in row.items()} for k, row in store._payloads.items()},
        "progress": {k: [[p.sequence, _encode(p.data)] for p in row] for k, row in store._progress.items()},
        "chunks": {k: [[p.cursor, p.attempt, _encode(p.data), p.terminal, p.skipped] for p in row] for k, row in store._chunks.items()},
        "chunk_sequence": store._chunk_sequence, "runnable": store._runnable,
        "lease_expiry": [[k, f, t] for (k, f), t in store._lease_expiry.items()],
        "idempotency": store._idempotency, "answers": store._answers,
        "terminal_cleanup": store._terminal_cleanup, "terminal_expiry": store._terminal_expiry,
        "chunk_expiry": store._chunk_expiry, "nonterminal": store._nonterminal,
        "execution_index": store._execution_index,
    }


def _restore(store, state):
    if state["version"] != 1:
        raise ValueError("unsupported durable execution snapshot version")
    for key, row in state["controls"].items():
        store._controls[key] = ExecutionControl(**{**row, "status": ExecutionStatus(row["status"])})
    store._payloads = {k: {PayloadKind(p): _decode(v) for p,v in row.items()} for k,row in state["payloads"].items()}
    store._progress = {k: [ProgressEvent(seq,_decode(v)) for seq,v in rows] for k,rows in state["progress"].items()}
    store._chunks = {k: deque((StreamChunk(c,a,_decode(v),t,s) for c,a,v,t,s in rows),
                             maxlen=max(1,store.config.max_stream_chunks)) for k,rows in state["chunks"].items()}
    store._chunk_sequence = state["chunk_sequence"]
    store._runnable = state["runnable"]
    store._lease_expiry = {(k,f):t for k,f,t in state["lease_expiry"]}
    store._idempotency = {k:tuple(v) for k,v in state["idempotency"].items()}
    store._answers = state["answers"]
    store._terminal_cleanup = {k:(a,b,c,tuple(d)) for k,(a,b,c,d) in state["terminal_cleanup"].items()}
    store._terminal_expiry = [tuple(v) for v in state["terminal_expiry"]]
    store._chunk_expiry = [tuple(v) for v in state["chunk_expiry"]]
    store._nonterminal = state["nonterminal"]
    store._execution_index = state["execution_index"]


def _persist(method):
    @wraps(method)
    async def call(self, *args, **kwargs):
        return await asyncio.to_thread(self._execute, method, args, kwargs)
    return call


class MatrixOneExecutionStore:
    def __init__(self, url: str, deployment: str, *, config: StoreConfig | None = None):
        target = urlsplit(url)
        if target.scheme != "matrixone" or not target.hostname or not target.path.strip("/"):
            raise ValueError("durable MatrixOne storage requires a database URL")
        if not deployment:
            raise ValueError("deployment cannot be empty")
        self.deployment = deployment
        self.config = config or StoreConfig()
        self._part_size = 1 << 20
        self._inline_limit = 4 << 20
        self._connection = dict(host=target.hostname,port=target.port or 6001,user=unquote(target.username or ""),
                                password=unquote(target.password or ""),database=unquote(target.path[1:]),charset="utf8mb4",binary_prefix=True)

    async def initialize(self):
        def create():
            with pymysql.connect(**self._connection,autocommit=True) as db, db.cursor() as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS hayhooks_executions (deployment VARCHAR(512) PRIMARY KEY, state LONGTEXT NOT NULL)")
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS hayhooks_execution_parts ("
                    "deployment VARCHAR(512), part_no INT UNSIGNED, body MEDIUMBLOB NOT NULL, "
                    "PRIMARY KEY (deployment, part_no))"
                )
                cur.execute("SELECT @@max_allowed_packet")
                # Bound a single escaped SQL parameter including its statement framing.
                budget = max(1, (int(cur.fetchone()[0]) - 512) // 2)
                self._part_size = min(1 << 20, budget)
                self._inline_limit = min(4 << 20, budget)
                empty=json.dumps(_snapshot(MemoryExecutionStore(self.deployment,config=self.config)))
                cur.execute("INSERT INTO hayhooks_executions VALUES (%s,%s) ON DUPLICATE KEY UPDATE deployment=VALUES(deployment)",(self.deployment,empty))
        await asyncio.to_thread(create)

    def _read_snapshot(self, cur, header):
        if not header.startswith("parts-v1:"):
            return header, ()
        _, count, digest = header.split(":")
        cur.execute(
            "SELECT part_no, body FROM hayhooks_execution_parts WHERE deployment=%s ORDER BY part_no",
            (self.deployment,),
        )
        rows = cur.fetchall()
        if len(rows) != int(count) or any(number != i for i, (number, _) in enumerate(rows)):
            raise ValueError("incomplete durable execution snapshot")
        parts = tuple(bytes(body) for _, body in rows)
        raw = b"".join(parts)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("durable execution snapshot checksum differs")
        return raw.decode("utf-8"), parts

    def _write_snapshot(self, cur, state, old_parts):
        raw = state.encode("utf-8")
        if len(raw) <= self._inline_limit:
            header = state
            count = 0
        else:
            count = (len(raw) + self._part_size - 1) // self._part_size
            for number in range(count):
                start = number * self._part_size
                body = raw[start:start + self._part_size]
                if number < len(old_parts) and old_parts[number] == body:
                    continue
                cur.execute(
                    "INSERT INTO hayhooks_execution_parts (deployment,part_no,body) VALUES (%s,%s,%s) "
                    "ON DUPLICATE KEY UPDATE body=VALUES(body)",
                    (self.deployment, number, body),
                )
            header = f"parts-v1:{count}:{hashlib.sha256(raw).hexdigest()}"
        if len(old_parts) > count:
            cur.execute(
                "DELETE FROM hayhooks_execution_parts WHERE deployment=%s AND part_no >= %s",
                (self.deployment, count),
            )
        cur.execute("UPDATE hayhooks_executions SET state=%s WHERE deployment=%s", (header, self.deployment))

    def _execute(self, method, args, kwargs):
        with pymysql.connect(**self._connection) as db, db.cursor() as cur:
            cur.execute("SELECT state FROM hayhooks_executions WHERE deployment=%s FOR UPDATE",(self.deployment,))
            saved=cur.fetchone()
            if not saved:
                raise RuntimeError("execution store must be initialized before serving")
            cur.execute("SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS SIGNED)")
            now=int(cur.fetchone()[0])
            store=MemoryExecutionStore(self.deployment,config=self.config,clock=lambda:now)
            state, parts = self._read_snapshot(cur, saved[0])
            _restore(store,json.loads(state))
            result=asyncio.run(method(store,*args,**kwargs))
            updated=json.dumps(_snapshot(store),separators=(",",":"),ensure_ascii=False)
            if updated != state:
                self._write_snapshot(cur, updated, parts)
            db.commit()
            return result

    submit = _persist(MemoryExecutionStore.submit)
    claim = _persist(MemoryExecutionStore.claim)
    transition = _persist(MemoryExecutionStore.transition)
    maintain = _persist(MemoryExecutionStore.maintain)
    read = _persist(MemoryExecutionStore.read)
    read_public = _persist(MemoryExecutionStore.read_public)
    read_control = _persist(MemoryExecutionStore.read_control)
    list_controls = _persist(MemoryExecutionStore.list_controls)
    append_chunks = _persist(MemoryExecutionStore.append_chunks)
    read_chunks = _persist(MemoryExecutionStore.read_chunks)
    operational_counts = _persist(MemoryExecutionStore.operational_counts)

    async def wait_chunks(self, run_id, after, timeout):
        loop=asyncio.get_running_loop()
        until=loop.time()+timeout
        while True:
            rows=await self.read_chunks(run_id,after)
            remaining=until-loop.time()
            if rows or remaining<=0:
                return rows
            await asyncio.sleep(min(remaining,0.05))
