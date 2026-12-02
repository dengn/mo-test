"""Verify the default durable admission limit, idempotency and freed capacity against real Redis."""
import asyncio
import contextlib
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import pymysql
import redis
import redislite
from app_sweep import create
from component_trial import dump

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"sources/hayhooks/src"))
from hayhooks.durable.engine import Claim,Complete,PayloadKind,initial_control
from hayhooks.durable.matrixone import MatrixOneExecutionStore
from hayhooks.durable.redis import RedisExecutionStore
from hayhooks.durable.store import ExecutionAdmissionError
from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

async def main(database):
    out=root/"results"
    sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
    original="sweep_capacity_hayhooks_"+sha[:8]
    evidence=json.loads((out/original/"readback.json").read_text())
    assert evidence["verified_write_acks"]==999 and evidence["build"]==sha
    folder=out/database
    folder.mkdir()
    create(database)
    def matrix():
        return MatrixOneExecutionStore("matrixone://root:111@127.0.0.1:16001/"+database,"pipeline")
    await matrix().initialize()
    connect=dict(host="127.0.0.1",port=16001,user="root",password="111",charset="utf8mb4")
    with pymysql.connect(database=original,**connect) as source,source.cursor() as src:
        src.execute("SELECT state FROM hayhooks_executions WHERE deployment='pipeline'")
        saved=src.fetchone()[0]
    with pymysql.connect(database=database,**connect) as target,target.cursor() as dest:
        dest.execute("UPDATE hayhooks_executions SET state=%s WHERE deployment='pipeline'",(saved,))
        target.commit()
        dest.execute("SELECT state FROM hayhooks_executions WHERE deployment='pipeline'")
        assert dest.fetchone()[0]==saved
    clone_sha=hashlib.sha256(saved.encode()).hexdigest()
    results={}
    with tempfile.TemporaryDirectory(prefix="hay-admit-") as directory,contextlib.ExitStack() as stack:
        socket=str(Path(directory)/"redis.sock")
        exe=Path(redislite.__file__).parent/"bin/redis-server"
        log=stack.enter_context((folder/"redis.log").open("w"))
        server=subprocess.Popen([exe,"--port","0","--unixsocket",socket,"--unixsocketperm","700","--dir",directory,"--save","","--appendonly","no"],stdout=log,stderr=subprocess.STDOUT)
        def stop():
            server.terminate()
            server.wait(timeout=15)
        stack.callback(stop)
        admin=redis.Redis(unix_socket_path=socket)
        stack.callback(admin.close)
        for _ in range(120):
            try:
                if admin.ping():break
            except redis.ConnectionError:time.sleep(.05)
        for backend in ("redis","matrixone"):
            clients=[]
            def open_store():
                if backend=="matrixone":return matrix()
                client=Redis(unix_socket_path=socket,protocol=2,retry=Retry(NoBackoff(),0))
                clients.append(client)
                return RedisExecutionStore(client,"pipeline")
            def control(key):
                return initial_control(run_id=key,idempotency_digest=key,idempotency_binding_digest=key,
                    deployment="pipeline",definition_revision="v1",owner_id="owner",kind="pipeline",now_ms=0)
            def body(i):return ("记录 "+str(i)+" 🪶").encode()
            s=open_store()
            await s.initialize()
            if backend=="redis":
                for i in range(-1,999):assert (await s.submit(control("item-"+str(i)),body(i))).created
            counts=await s.operational_counts(revision="v1")
            assert counts["nonterminal"]==s.config.max_nonterminal_executions==1000
            assert not (await s.submit(control("item--1"),body(-1))).created
            try:await s.submit(control("new-admission"),b"new")
            except ExecutionAdmissionError:pass
            else:raise AssertionError("Full deployment accepted another new execution")
            lease=await s.claim(Claim("admission-worker",0,60000,3,"v1",b"max"))
            assert lease
            job=lease.next_control.run_id
            assert (await s.operational_counts(revision="v1"))["nonterminal"]==1000
            await s.transition(job,Complete(lease.next_control.fence,"admission-worker",0,b"done"))
            assert (await s.operational_counts(revision="v1"))["nonterminal"]==999
            assert (await s.submit(control("new-admission"),b"new")).created
            for client in clients:await client.aclose()
            clients.clear()
            fresh=open_store()
            await fresh.initialize()
            check=await fresh.read(job)
            new=await fresh.read("new-admission")
            assert check.payloads[PayloadKind.RESULT]==b"done" and new.payloads[PayloadKind.INPUT]==b"new"
            final=(await fresh.operational_counts(revision="v1"))["nonterminal"]
            assert final==1000
            results[backend]=dict(limit=1000,at_capacity=counts["nonterminal"],duplicate_submission_created=False,
                new_submission_at_limit="ExecutionAdmissionError",after_completion=999,after_new_admission=final,
                recovered_completed_status=check.control.status.value)
            for client in clients:await client.aclose()
    assert results["redis"]==results["matrixone"]
    dump(folder/"verified.json",dict(build=sha,reference="Redis",project="hayhooks",source_capacity_stage=original,
         cloned_state_bytes=len(saved.encode()),cloned_state_sha256=clone_sha,matched=results["redis"]))

if __name__=="__main__":asyncio.run(main(sys.argv[1]))
