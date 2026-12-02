"""Exercise Hayhooks' exact admission byte limits, atomicity and configuration on both real stores."""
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

from app_sweep import create
from component_trial import dump
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(os.environ.get("MO_HAYHOOKS_TEST_SOURCE",root/"sources/hayhooks"))/"src"))
from hayhooks.durable.engine import Claim, Complete, PayloadKind, initial_control
from hayhooks.durable.store import CHUNK_CURSOR_START, ExecutionPayloadSizeError, StoreConfig

def field(label, size):
    return hashlib.shake_256(label.encode()).digest(size)

async def rejected(action):
    try:
        await action
    except ExecutionPayloadSizeError as exc:
        return str(exc)
    raise AssertionError("expected application byte-limit rejection")

async def probe(phase, backend, database, mode):
    deployment = "limits-"+mode
    cfg = StoreConfig() if mode=="default" else StoreConfig(max_payload_bytes=2_000_000, max_progress_event_bytes=16_384, max_stream_chunk_bytes=128_000)
    client = None
    if backend=="matrixone":
        from hayhooks.durable.matrixone import MatrixOneExecutionStore
        store = MatrixOneExecutionStore("matrixone://root:111@127.0.0.1:16001/"+database,deployment,config=cfg)
    else:
        from hayhooks.durable.redis import RedisExecutionStore
        from redis.asyncio import Redis
        from redis.backoff import NoBackoff
        from redis.retry import Retry
        client = Redis(unix_socket_path=os.environ["HAY_LIMIT_SOCKET"],protocol=2,retry=Retry(NoBackoff(),0))
        store = RedisExecutionStore(client,deployment,config=cfg)
    def control(key):
        return initial_control(run_id=key,idempotency_digest=key,idempotency_binding_digest=key,
            deployment=deployment,definition_revision="v1",owner_id="me",kind="pipeline",now_ms=0)
    sizes={"input":cfg.max_payload_bytes,"result":cfg.max_payload_bytes,"event":cfg.max_progress_event_bytes,"chunk":cfg.max_stream_chunk_bytes}
    data={k:field(k,v) for k,v in sizes.items()}
    try:
        await store.initialize()
        if phase=="warm":
            failures={}
            failures["input"]=await rejected(store.submit(control("too-big"),data["input"]+b"!"))
            assert await store.read("too-big") is None
            assert (await store.submit(control("exact"),data["input"])).created
            lease=await store.claim(Claim("worker",0,300000,3,"v1",b"max"))
            assert lease.next_control.run_id=="exact"
            fence=lease.next_control.fence
            failures["chunk"]=await rejected(store.append_chunks("exact",1,fence,"worker",[b"would-be-first",data["chunk"]+b"!"]))
            assert not await store.read_chunks("exact",CHUNK_CURSOR_START)
            await store.append_chunks("exact",1,fence,"worker",[data["chunk"]])
            failures["result"]=await rejected(store.transition("exact",Complete(fence,"worker",0,data["result"]+b"!")))
            failures["event"]=await rejected(store.transition("exact",Complete(fence,"worker",0,b"would-be-result",progress_events=(data["event"]+b"!",))))
            check=await store.read("exact")
            assert PayloadKind.RESULT not in check.payloads and not check.progress and check.control.status.value=="running"
            await store.transition("exact",Complete(fence,"worker",0,data["result"],progress_events=(data["event"],)))
            return dict(rejected_at={k:v+1 for k,v in sizes.items()},errors=failures,atomic_rejections=True)
        row=await store.read("exact")
        public=await store.read_public("exact")
        assert public and PayloadKind.INPUT not in public.payloads and row.payloads[PayloadKind.INPUT]==data["input"]
        assert row.payloads[PayloadKind.RESULT]==public.payloads[PayloadKind.RESULT]==data["result"]
        assert [r.data for r in row.progress]==[data["event"]]
        chunks=await store.read_chunks("exact",CHUNK_CURSOR_START)
        assert [r.data for r in chunks if not r.terminal]==[data["chunk"]] and chunks[-1].terminal
        assert await store.read("too-big") is None
        return dict(verified_at=sizes,sha256={k:hashlib.sha256(v).hexdigest() for k,v in data.items()},terminal=row.control.status.value)
    finally:
        if client is not None:await client.aclose()

def main(db):
    import redis
    import redislite
    out=root/"results"/db
    out.mkdir()
    create(db)
    with tempfile.TemporaryDirectory(prefix="hay-size-") as tmp,contextlib.ExitStack() as stack:
        socket=str(Path(tmp)/"redis.sock")
        prog=Path(redislite.__file__).parent/"bin/redis-server"
        log=stack.enter_context((out/"redis.log").open("w"))
        proc=subprocess.Popen([prog,"--port","0","--unixsocket",socket,"--unixsocketperm","700","--dir",tmp,"--save","","--appendonly","no"],stdout=log,stderr=subprocess.STDOUT)
        def stop():
            proc.terminate()
            proc.wait(timeout=15)
        stack.callback(stop)
        admin=redis.Redis(unix_socket_path=socket)
        stack.callback(admin.close)
        for _ in range(120):
            try:
                if admin.ping():break
            except redis.ConnectionError:time.sleep(.05)
        for mode in ("default","doubled"):
            for phase in ("warm","cold"):
                values=[]
                for backend in ("redis","matrixone"):
                    subprocess.run([sys.executable,__file__,phase,backend,db,mode],env=dict(os.environ,HAY_LIMIT_SOCKET=socket),check=True,capture_output=False,timeout=100)
                    values.append(json.loads((out/(backend+"-"+mode+"-"+phase+".json")).read_text()))
                assert values[0]==values[1]
    build=json.loads((root/"results/main-live-verified.json").read_text())
    dump(out/"verified.json",dict(project="hayhooks",build=build["sha"],binary_sha256=build["binary_sha256"],reference="Redis",separate_processes=True,
         results={mode:{phase:json.loads((out/("matrixone-"+mode+"-"+phase+".json")).read_text()) for phase in ("warm","cold")} for mode in ("default","doubled")}))
    coarse=root/"results"/("payload_hayhooks_"+build["sha"][:8])/"boundary.json"
    if coarse.is_file():
        summary=json.loads(coarse.read_text())
        summary.update(boundary="Hayhooks StoreConfig.max_payload_bytes",default_exact_verified_bytes=1_000_000,
                       default_first_rejected_bytes=1_000_001,
                       exact_limit_evidence=str((out/"verified.json").relative_to(root/"results")))
        dump(coarse,summary)
if __name__=="__main__":
    if len(sys.argv)==2:main(sys.argv[1])
    else:
        phase,backend,db,mode=sys.argv[1:]
        dump(root/"results"/db/(backend+"-"+mode+"-"+phase+".json"),asyncio.run(probe(phase,backend,db,mode)))
