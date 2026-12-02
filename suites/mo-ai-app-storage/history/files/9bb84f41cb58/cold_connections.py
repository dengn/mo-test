"""Observe SQLAlchemy connections for this run's database and renew pools before application recovery."""
import asyncio
import json
import threading
import time
import weakref


class RecoveryConnections:
    def __init__(self, database, folder):
        self.database = database
        self.folder = folder
        self.engines = weakref.WeakSet()
        self.cold = False
        self.warm_count = 0
        self.fresh_count = 0
        self.reused_count = 0
        self.lock = threading.Lock()
        self.cold_statements=0
        self.next_progress=0
        try:
            from sqlalchemy import event
            from sqlalchemy.engine import Engine
        except ImportError:
            return
        event.listen(Engine, "before_cursor_execute", self.observe)

    def observe(self, conn, cursor, statement, parameters, context, executemany):
        engine = conn.engine
        if engine.url.database != self.database or engine.url.host != "127.0.0.1":
            return
        if self.cold:
            with self.lock:
                self.cold_statements+=1
                now=time.monotonic()
                if now>=self.next_progress:
                    self.next_progress=now+15
                    progress=self.folder/"sql-recovery-activity.json"
                    tmp=progress.with_suffix(".part")
                    tmp.write_text(json.dumps(dict(statements=self.cold_statements,updated=time.time())))
                    tmp.replace(progress)
        info = conn.info
        marker = info.get("_matrixone_workload_phase")
        if marker == ("cold" if self.cold else "warm"):
            return
        with self.lock:
            self.engines.add(engine)
            if self.cold:
                if marker == "warm":
                    self.reused_count += 1
                else:
                    self.fresh_count += 1
                info["_matrixone_workload_phase"] = "cold"
            else:
                self.warm_count += 1
                info["_matrixone_workload_phase"] = "warm"

    async def renew(self):
        with self.lock:
            engines = list(self.engines)
        for engine in engines:
            if getattr(engine.dialect, "is_async", False):
                from sqlalchemy.ext.asyncio import AsyncEngine
                await AsyncEngine(engine).dispose()
            else:
                await asyncio.to_thread(engine.dispose)
        self.cold = True

    def finish(self):
        stats = dict(observed_warm_connections=self.warm_count, new_cold_connections=self.fresh_count,
                     warm_connections_reused_during_cold=self.reused_count,
                     observation="SQLAlchemy statements on the named MatrixOne database; other drivers use the application-specific recovery path")
        (self.folder / "sqlalchemy-reconnection.json").write_text(json.dumps(stats, indent=2))
        if self.reused_count:
            raise RuntimeError("Application recovery used a connection that remained open from the warm workload")
