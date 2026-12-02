"""Observe physical SQLAlchemy and Django connections on the target database during recovery."""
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
        self.django_counts={"warm":0,"cold":0}
        self.django_sessions={"warm":set(),"cold":set()}
        self.next_django_progress=0
        try:
            from django.db.backends.signals import connection_created
        except ImportError:
            pass
        else:
            connection_created.connect(self.django_opened,weak=False)
        try:
            from sqlalchemy import event
            from sqlalchemy.engine import Engine
        except ImportError:
            return
        event.listen(Engine, "before_cursor_execute", self.observe)

    def django_opened(self,sender,connection,**kwargs):
        settings=connection.settings_dict
        if settings.get("NAME")!=self.database or settings.get("HOST")!="127.0.0.1" or str(settings.get("PORT"))!="16001":
            return
        phase="cold" if self.cold else "warm"
        native_id=getattr(connection.connection,"thread_id",None)
        with self.lock:
            self.django_counts[phase]+=1
            if callable(native_id):
                self.django_sessions[phase].add(int(native_id()))
            if self.cold and time.monotonic()>=self.next_django_progress:
                self.next_django_progress=time.monotonic()+15
                path=self.folder/"django-recovery-activity.json"
                tmp=path.with_suffix(".part")
                tmp.write_text(json.dumps(dict(connections=self.django_counts["cold"],updated=time.time())))
                tmp.replace(path)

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

    def finish(self,has_records=True):
        stats = dict(observed_warm_connections=self.warm_count, new_cold_connections=self.fresh_count,
                     warm_connections_reused_during_cold=self.reused_count,
                     observation="SQLAlchemy statements on the named MatrixOne database; other drivers use the application-specific recovery path")
        (self.folder / "sqlalchemy-reconnection.json").write_text(json.dumps(stats, indent=2))
        if self.reused_count:
            raise RuntimeError("Application recovery used a connection that remained open from the warm workload")
        if self.django_counts["warm"]:
            warm=self.django_sessions["warm"]
            cold=self.django_sessions["cold"]
            overlap=warm & cold
            evidence=dict(warm_opens=self.django_counts["warm"],cold_opens=self.django_counts["cold"],
                          distinct_warm_session_ids=len(warm),distinct_cold_session_ids=len(cold),
                          overlapping_session_ids=len(overlap),warm_id_sample=sorted(warm)[:8],
                          cold_id_sample=sorted(cold)[:8],driver_id_source="DB-API thread_id() when provided")
            (self.folder/"django-reconnection.json").write_text(json.dumps(evidence,indent=2))
            if overlap or (has_records and not self.django_counts["cold"]):
                raise RuntimeError("Django recovery did not switch to fresh target database sessions")
