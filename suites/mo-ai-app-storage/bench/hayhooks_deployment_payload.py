"""Grow one deployment with multiple large, individually valid requests and cold-check each admission."""
import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import pymysql
from app_sweep import create
from component_trial import dump
from hayhooks_payload_limits import root,field
from hayhooks.durable.engine import PayloadKind,initial_control
from hayhooks.durable.store import StoreConfig

SIZE=8_000_000
TARGET=8

def control(i):
    key=f"large-{i}"
    return initial_control(run_id=key,idempotency_digest=key,idempotency_binding_digest=key,
        deployment="large-queue",definition_revision="v1",owner_id="local",kind="pipeline",now_ms=0)

async def exercise(backend,phase,database,directory):
    cfg=StoreConfig(max_payload_bytes=SIZE)
    client=None
    if backend=="redis":
        from redis.asyncio import Redis
        from redis.retry import Retry
        from redis.backoff import NoBackoff
        from hayhooks.durable.redis import RedisExecutionStore
        client=Redis(unix_socket_path=os.environ["HAY_DEPLOYMENT_SOCKET"],protocol=2,retry=Retry(NoBackoff(),0))
        store=RedisExecutionStore(client,"large-queue",config=cfg)
    else:
        from hayhooks.durable.matrixone import MatrixOneExecutionStore
        store=MatrixOneExecutionStore("matrixone://root:111@127.0.0.1:16001/"+database,"large-queue",config=cfg)
    try:
        await store.initialize()
        def value(i):return field("deployment-large-"+str(i),SIZE)
        if phase=="warm":
            acknowledgements=[]
            failures=[]
            for i in range(TARGET):
                blob=value(i)
                digest=hashlib.sha256(blob).hexdigest()
                started=time.monotonic()
                try:
                    result=await store.submit(control(i),blob)
                except Exception as exc:
                    failures.append(dict(key=i,exception=type(exc).__name__,error=str(exc)[:1200]))
                    break
                assert result.created
                acknowledgements.append(dict(key=i,sha256=digest,elapsed_s=time.monotonic()-started))
                dump(directory/(backend+"-warm-progress.json"),dict(accepted=acknowledgements))
            return dict(accepted=acknowledgements,failures=failures)
        saved=json.loads((directory/(backend+"-warm.json")).read_text())
        recovered=[]
        for row in saved["accepted"]:
            record=await store.read(control(row["key"]).run_id)
            assert record and record.payloads[PayloadKind.INPUT]==value(row["key"])
            assert hashlib.sha256(record.payloads[PayloadKind.INPUT]).hexdigest()==row["sha256"]
            recovered.append(row["sha256"])
        for failure in saved["failures"]:
            assert await store.read(control(failure["key"]).run_id) is None
        counts=await store.operational_counts(revision="v1")
        assert counts["nonterminal"]==len(recovered)
        return dict(all_acknowledged_sha256=recovered,absent_failed_keys=[r["key"] for r in saved["failures"]],nonterminal=counts["nonterminal"])
    finally:
        if client:await client.aclose()

def run(database):
    import redis
    import redislite
    folder=root/"results"/database
    folder.mkdir()
    create(database)
    build=json.loads((root/"results/main-live-verified.json").read_text())
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111") as db,db.cursor() as cur:
        cur.execute("SELECT @@max_allowed_packet"); packet=int(cur.fetchone()[0])
    with tempfile.TemporaryDirectory(prefix="hay-deploy-") as tmp,contextlib.ExitStack() as stack:
        socket=str(Path(tmp)/"redis.sock")
        log=stack.enter_context((folder/"redis.log").open("w"))
        proc=subprocess.Popen([Path(redislite.__file__).parent/"bin/redis-server","--port","0","--unixsocket",socket,"--unixsocketperm","700","--dir",tmp,"--save","","--appendonly","no"],stdout=log,stderr=subprocess.STDOUT)
        def stop():
            proc.terminate()
            proc.wait(timeout=15)
        stack.callback(stop)
        admin=redis.Redis(unix_socket_path=socket);stack.callback(admin.close)
        for _ in range(120):
            try:
                if admin.ping():break
            except redis.ConnectionError:time.sleep(.05)
        for backend in ("redis","matrixone"):
            for phase in ("warm","cold"):
                subprocess.run([sys.executable,__file__,database,backend,phase],env=dict(os.environ,HAY_DEPLOYMENT_SOCKET=socket),check=True,timeout=200)
    def read(backend,phase):return json.loads((folder/(backend+"-"+phase+".json")).read_text())
    reference=read("redis","cold")
    assert len(reference["all_acknowledged_sha256"])==TARGET
    cold=read("matrixone","cold")
    assert cold["all_acknowledged_sha256"] and cold["all_acknowledged_sha256"]==reference["all_acknowledged_sha256"][:cold["nonterminal"]]
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=database) as db,db.cursor() as cur:
        cur.execute("SELECT OCTET_LENGTH(state) FROM hayhooks_executions WHERE deployment='large-queue'")
        durable_bytes=int(cur.fetchone()[0])
    source=Path(sys.modules["hayhooks"].__file__).resolve().parent/"durable/matrixone.py"
    dump(folder/"verified.json",dict(build=build["sha"],binary_sha256=build["binary_sha256"],project="hayhooks",reference="Redis",input_bytes_each=SIZE,
        configured_max_payload_bytes=SIZE,nonterminal_limit=StoreConfig().max_nonterminal_executions,configured_requests=TARGET,
        server_max_allowed_packet=packet,matrixone_cold_accepted=cold["nonterminal"],redis_cold_accepted=reference["nonterminal"],
        original_state_column_bytes=durable_bytes,rejected=read("matrixone","warm")["failures"],failed_keys_absent=cold["absent_failed_keys"],
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
if __name__=="__main__":
    db=sys.argv[1]
    if len(sys.argv)==2:run(db)
    else:
        backend,phase=sys.argv[2:]
        folder=root/"results"/db
        dump(folder/(backend+"-"+phase+".json"),asyncio.run(exercise(backend,phase,db,folder)))
