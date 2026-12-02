import asyncio,json,os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"sources/hayhooks/src"))
from hayhooks.durable.engine import initial_control,Claim,Complete,PayloadKind
from hayhooks.durable.store import StoreConfig,CHUNK_CURSOR_START
async def run():
    phase,receipt=sys.argv[1:]
    config=StoreConfig(lease_commit_safety_ms=5,max_stream_chunks=3,monitoring_enabled=True)
    if url:=os.getenv("APP_MATRIXONE_URL"):
        from hayhooks.durable.matrixone import MatrixOneExecutionStore
        store=MatrixOneExecutionStore(url,"scoped-pipeline",config=config)
    else:
        from hayhooks.durable.redis import RedisExecutionStore
        from redis.asyncio import Redis
        from redis.backoff import NoBackoff
        from redis.retry import Retry
        store=RedisExecutionStore(Redis(unix_socket_path=os.environ["APP_REDIS_SOCKET"],protocol=2,retry=Retry(NoBackoff(),0)),"scoped-pipeline",config=config)
    await store.initialize()
    if phase=="warm":
        ctrl=initial_control(run_id="task-1",idempotency_digest="local-fixture",idempotency_binding_digest="content",deployment=store.deployment,definition_revision="v1",owner_id="owner",kind="pipeline",now_ms=0)
        assert (await store.submit(ctrl,b'input')).created
        assert not (await store.submit(ctrl,b'input')).created
        claim=await store.claim(Claim("worker",0,60000,3,"v1",b"max"))
        assert claim and claim.next_control.run_id=="task-1"
        fence=claim.next_control.fence
        await store.append_chunks("task-1",1,fence,"worker",[b"one",b"two",b"three"])
        await store.transition("task-1",Complete(fence,"worker",0,"完成".encode(),progress_events=(b"done",)))
    else:
        row=await store.read("task-1")
        public=await store.read_public("task-1")
        assert row and public and PayloadKind.INPUT not in public.payloads
        chunks=await store.read_chunks("task-1",CHUNK_CURSOR_START)
        result=[row.control.status.value,row.payloads[PayloadKind.RESULT].decode(),[(c.data.decode(),c.terminal) for c in chunks],await store.operational_counts(revision="v1")]
        assert result[1]=="完成" and chunks[-1].terminal and not result[-1]["nonterminal"]
        Path(receipt).write_text(json.dumps(result,ensure_ascii=False))
asyncio.run(run())
