"""Exercise the upstream public execution-store contracts on real Redis and MatrixOne."""
import asyncio
import contextlib
from dataclasses import replace
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback

from app_sweep import create
from component_trial import dump
from workload_metadata import snapshot
from measurement_window import active_case

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sources/hayhooks"
sys.path[:0] = [str(SOURCE / "src"), str(SOURCE / "tests")]
import durable_store_contract as contract
import redis
import redislite
from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from hayhooks.durable.engine import PayloadKind
from hayhooks.durable.matrixone import MatrixOneExecutionStore
from hayhooks.durable.redis import RedisExecutionStore

CASES = {
    "store_contract": ["run_1"],
    "answer_key_contract": ["run_1"],
    "revision_routing_contract": ["run_a_old", "run_b_new"],
    "lowered_limits_keep_data_readable": ["run_1"],
    "discard_progress_contract": ["run_keep", "run_discard"],
    "maintenance_backlog_contract": [f"run_{n}" for n in range(150)],
    "terminal_markers_contract": [f"run_{n}" for n in range(4)],
    "terminal_markers_without_chunks": [f"run_{n}" for n in range(4)],
    "cancel_after_lease_expiry_contract": ["run_1"],
    "lost_lease_budget_contract": ["run_1"],
}


@contextlib.contextmanager
def redis_socket(folder):
    with tempfile.TemporaryDirectory(prefix="hay-contract-") as directory, (folder / "redis.log").open("w") as log:
        sock = str(Path(directory) / "r.sock")
        program = Path(redislite.__file__).parent / "bin/redis-server"
        server = subprocess.Popen([program, "--port", "0", "--unixsocket", sock, "--unixsocketperm", "700", "--save", "", "--appendonly", "no", "--dir", directory], stdout=log, stderr=subprocess.STDOUT)
        try:
            with redis.Redis(unix_socket_path=sock) as admin:
                for _ in range(100):
                    try:
                        if admin.ping():
                            break
                    except redis.ConnectionError:
                        time.sleep(.05)
                else:
                    raise RuntimeError("local Redis startup timed out")
            yield sock
        finally:
            server.terminate()
            server.wait(timeout=15)


async def exercise(backend, database, sock, case):
    clients = []
    config = contract.CONTRACT_CONFIG
    name = case
    if case == "terminal_markers_without_chunks":
        name = "terminal_markers_contract"
        config = replace(config, max_stream_chunks=0)

    def opened(cfg):
        if backend == "matrixone":
            return MatrixOneExecutionStore("matrixone://root:111@127.0.0.1:16001/" + database, case, config=cfg)
        client = Redis(unix_socket_path=sock, protocol=2, retry=Retry(NoBackoff(), 0))
        clients.append(client)
        return RedisExecutionStore(client, case, config=cfg)

    try:
        store = opened(config)
        await store.initialize()
        if name == "terminal_markers_contract":
            # Observe the upstream calls unchanged, including which lease a worker held at entry.
            operations = []
            for method_name in ("claim", "transition", "maintain"):
                original = getattr(store, method_name)
                async def recorded(*args, _name=method_name, _original=original, **kwargs):
                    start = time.time_ns() // 1_000_000
                    record = dict(method=_name, started_ms=start, command=type(args[-1]).__name__ if args else None)
                    if args and isinstance(args[0], str):
                        record["run"] = args[0]
                    try:
                        result = await _original(*args, **kwargs)
                        ctrl = getattr(result, "next_control", None)
                        if ctrl:
                            record.update(run=ctrl.run_id, expiry_ms=ctrl.lease_expires_at_ms, status=ctrl.status.value)
                        return result
                    except Exception as error:
                        record["error"] = type(error).__name__
                        raise
                    finally:
                        record["finished_ms"] = time.time_ns() // 1_000_000
                        operations.append(record)
                setattr(store, method_name, recorded)
            try:
                await getattr(contract, "assert_" + name)(store)
            finally:
                dump(ROOT / "results" / database / f"{case}.{backend}.timings.json", operations)
        else:
            await getattr(contract, "assert_" + name)(store)
        if clients:
            await clients.pop().aclose()
        cold = opened(store.config)
        await cold.initialize()
        rows = {}
        for key in CASES[case]:
            row = await cold.read(key)
            assert row is not None, key
            rows[key] = dict(status=row.control.status.value, attempt=row.control.run_attempt,
                             recoveries=row.control.lease_recoveries, version=row.control.version,
                             progress=[(event.sequence, event.data.hex()) for event in row.progress],
                             payloads={k.value:v.hex() for k,v in row.payloads.items() if k in (PayloadKind.INPUT, PayloadKind.RESULT, PayloadKind.ERROR)})
        return dict(counts=await cold.operational_counts(revision="v1"), rows=rows)
    finally:
        for client in clients:
            await client.aclose()


def main(stage):
    att = json.loads((ROOT / "results/main-live-verified.json").read_text())
    assert stage.startswith("sweep_hayhooks_contract_" + att["sha"][:8] + "_")
    folder = ROOT / "results" / stage
    folder.mkdir()
    outcomes = {}
    with (ROOT / "results/.measurement-window.lock").open("a") as gate, redis_socket(folder) as sock:
        while True:
            fcntl.flock(gate, fcntl.LOCK_EX)
            if not active_case(ROOT / "results"):
                break
            fcntl.flock(gate, fcntl.LOCK_UN)
            time.sleep(1)
        create(stage)
        snapshot("hayhooks", folder, "upstream public durable-store contracts, followed by independent client readback")
        for case in CASES:
            records = {}
            for backend in ("redis", "matrixone"):
                try:
                    records[backend] = asyncio.run(exercise(backend, stage, sock, case))
                    dump(folder / f"{case}.{backend}.json", records[backend])
                except Exception:
                    (folder / f"{case}.{backend}.log").write_text(traceback.format_exc())
            matched = len(records) == 2 and records["redis"] == records["matrixone"]
            outcomes[case] = dict(passed=list(records), matched=matched, cold_runs=len(CASES[case]))
            dump(folder / "outcomes.json", outcomes)
    assert all(row["matched"] for row in outcomes.values()), outcomes
    dump(folder / "verified.json", dict(project="hayhooks", build=att["sha"], binary_sha256=att["binary_sha256"],
         upstream_file="tests/durable_store_contract.py", upstream_file_sha256=hashlib.sha256(Path(contract.__file__).read_bytes()).hexdigest(),
         cases=outcomes, checked_runs_per_backend=sum(len(keys) for keys in CASES.values())))


if __name__ == "__main__":
    main(sys.argv[1])
