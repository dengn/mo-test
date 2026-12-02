"""Measure native lease timing and verify fenced completion after expiry with Hayhooks' Redis oracle."""
import asyncio
import fcntl
import json
from pathlib import Path
import sys
import time

from hayhooks_store_contracts import ROOT, Redis, RedisExecutionStore, MatrixOneExecutionStore, Retry, NoBackoff, redis_socket
from app_sweep import create
from component_trial import dump
from workload_metadata import snapshot
from hayhooks.durable.engine import Claim, Complete, ExecutionLeaseLostError, PayloadKind, initial_control
from hayhooks.durable.store import StoreConfig


async def one(backend, sock, stage, duration, expired):
    clients=[]
    deployment=f"lease-{duration}-{'expired' if expired else 'current'}"
    config=StoreConfig(lease_commit_safety_ms=10)
    def open_store():
        if backend=="matrixone":
            return MatrixOneExecutionStore("matrixone://root:111@127.0.0.1:16001/"+stage,deployment,config=config)
        client=Redis(unix_socket_path=sock,protocol=2,retry=Retry(NoBackoff(),0))
        clients.append(client)
        return RedisExecutionStore(client,deployment,config=config)
    try:
        store=open_store()
        await store.initialize()
        control=initial_control(run_id="job",idempotency_digest="job",idempotency_binding_digest="content",
                                deployment=deployment,definition_revision="v1",owner_id="owner",kind="pipeline",now_ms=0)
        assert (await store.submit(control,b"original input")).created
        first=await store.claim(Claim("first",0,duration,3,"v1",b"attempts"))
        assert first is not None
        start=time.time_ns()//1_000_000
        expiry=first.next_control.lease_expires_at_ms
        if expired:
            await asyncio.sleep(max(0,(expiry-start+60)/1000))
        at_finish=time.time_ns()//1_000_000
        old=Complete(first.next_control.fence,"first",0,b"first result")
        if expired:
            try:
                await store.transition("job",old)
            except ExecutionLeaseLostError:
                pass
            else:
                raise AssertionError("worker completed after lease expiry")
            assert await store.maintain(max_run_attempts=3,attempts_error=b"attempts")==1
            fresh=await store.claim(Claim("second",0,5000,3,"v1",b"attempts"))
            assert fresh.next_control.fence>first.next_control.fence
            try:
                await store.transition("job",old)
            except ExecutionLeaseLostError:
                pass
            else:
                raise AssertionError("previous fence completed after new claim")
            await store.transition("job",Complete(fresh.next_control.fence,"second",0,b"second result"))
        else:
            await store.transition("job",old)
        for client in clients:
            await client.aclose()
        clients.clear()
        cold=open_store()
        await cold.initialize()
        row=await cold.read("job")
        expected=b"second result" if expired else b"first result"
        assert row.payloads[PayloadKind.RESULT]==expected and row.payloads[PayloadKind.INPUT]==b"original input"
        assert row.control.status.value=="completed" and row.control.lease_recoveries==int(expired)
        counts=await cold.operational_counts(revision="v1")
        assert counts["nonterminal"]==counts["lease_expiry"]==0
        return dict(duration_ms=duration,expired=expired,remaining_ms_after_claim=expiry-start,
                    remaining_ms_before_completion=expiry-at_finish,
                    state=dict(result=expected.decode(),status=row.control.status.value,
                               recoveries=row.control.lease_recoveries,attempt=row.control.run_attempt,
                               superseded_worker_rejected_after_new_claim=expired))
    finally:
        for client in clients:
            await client.aclose()


def main(stage):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    assert stage.startswith("sweep_hayhooks_leases_"+att["sha"][:8]+"_")
    folder=out/stage
    folder.mkdir()
    results={}
    with (out/".measurement-window.lock").open("a") as window, redis_socket(folder) as sock:
        fcntl.flock(window,fcntl.LOCK_EX)
        create(stage)
        snapshot("hayhooks",folder,"lease duration, worker fencing, recovery and fresh result verification")
        for duration in (200,500,2000):
            for expired in (False,True):
                trace={backend:asyncio.run(one(backend,sock,stage,duration,expired)) for backend in ("redis","matrixone")}
                assert trace["redis"]["state"]==trace["matrixone"]["state"]
                results[f"{duration}-{'expired' if expired else 'current'}"]=trace
                dump(folder/"windows.json",results)
    first=out/("sweep_hayhooks_contract_"+att["sha"][:8]+"_1")
    second=out/("sweep_hayhooks_contract_"+att["sha"][:8]+"_2")
    trials=[json.loads((p/"outcomes.json").read_text()) for p in (first,second)]
    assert len(trials[0])==len(trials[1])==10 and all(any(t[case]["matched"] for t in trials) for case in trials[0])
    diagnostic=[]
    for trial, path in zip(trials,(first,second),strict=True):
        for case,v in trial.items():
            if not v["matched"]:
                raw=(path/(case+".matrixone.log")).read_text()
                assert "ExecutionLeaseLostError" in raw
                diagnostic.append(dict(case=case,stage=path.name,error="ExecutionLeaseLostError"))
    dump(folder/"verified.json",dict(project="hayhooks",build=att["sha"],binary_sha256=att["binary_sha256"],
         lease_durations_ms=[200,500,2000],paired_scenarios=len(results),different_worker_fencing_verified=True,
         matched_upstream_cases_across_two_attempts=10, matched_in_each_upstream_attempt=[sum(row["matched"] for row in t.values()) for t in trials],
         short_lease_failures=diagnostic, upstream_contract_cold_runs_across_distinct_cases=sum(v["cold_runs"] for v in trials[0].values())))


if __name__=="__main__":main(sys.argv[1])
