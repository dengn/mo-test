"""Reconcile concurrent usage events for one actual billing scope with the application and SQLite."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from component_trial import dump

ROOT = Path(__file__).resolve().parents[1]
SCOPE = dict(tenant_id="local-tenant", workspace_id="shared-workspace", user_id="shared-user")
MONTH = "2026-12"


def usage(store, key):
    return store.record_usage(**SCOPE, agent_id="agent", model="本机模型", input_tokens=key % 17 + 1,
                              output_tokens=key % 23 + 2, status="success", trace_id=f"bill-{key}",
                              month=MONTH, ts_s=1796083200 + key)


def application(phase, folder):
    sys.path.insert(0, str(ROOT / "sources/memoryforge"))
    from agent_runtime.product.usage_store import open_usage_store
    journal = folder / "events.json"
    store = open_usage_store(str(folder / "reference.sqlite"))
    if phase == "write":
        from load_environment import sample
        events, levels = [], []
        first = 0
        for width in (1, 2, 4, 8, 16, 32, 64, 128, 256):
            barrier = threading.Barrier(width, timeout=15)
            def worker(key):
                barrier.wait()
                try:
                    event = usage(store, key)
                    return dict(key=key, id=event.id, input=event.input_tokens, output=event.output_tokens)
                except Exception as error:
                    return dict(key=key, error=type(error).__name__, message=str(error)[:400])
            before = sample(folder)
            started = time.monotonic()
            with ThreadPoolExecutor(max_workers=width) as executor:
                rows = list(executor.map(worker, range(first, first + width)))
            elapsed = time.monotonic() - started
            events.extend(rows)
            failures = sum("error" in row for row in rows)
            levels.append(dict(clients=width, acknowledged=width-failures, errors=failures, seconds=elapsed,
                               environment_before=before, environment_after=sample(folder)))
            dump(journal, events)
            dump(folder / "burst-levels.json", levels)
            first += width
            if failures:
                break
        return

    events = [r for r in json.loads(journal.read_text()) if "id" in r]
    assert events and len({r["id"] for r in events}) == len(events)
    if phase == "reference":
        for event in events:
            usage(store, event["key"])
    elif phase != "cold":
        raise ValueError(phase)
    input_total = sum(event["key"] % 17 + 1 for event in events)
    output_total = sum(event["key"] % 23 + 2 for event in events)
    total = input_total + output_total
    assert store.get_month_usage(**SCOPE, month=MONTH) == total
    assert store.get_month_usage(**dict(SCOPE, tenant_id="other"), month=MONTH) == 0
    assert store.get_month_usage(**SCOPE, month="2026-11") == 0
    store.set_quota(**SCOPE, monthly_token_quota=total+1)
    summary, = store.list_usage_summary(**SCOPE, month=MONTH)
    assert (summary.request_count, summary.input_tokens, summary.output_tokens, summary.remaining_tokens) == (len(events), input_total, output_total, 1)
    assert store.check_quota(**SCOPE, month=MONTH, estimated_tokens=1).allowed
    assert store.check_quota(**SCOPE, month=MONTH, estimated_tokens=2).blocked
    dump(folder / (phase+".json"), dict(events=len(events), input_tokens=input_total, output_tokens=output_total,
         month_total=total, remaining=1, other_tenant=0, other_month=0, allowed_at_1=True, rejected_at_2=True))


def measure(stage):
    from app_sweep import create
    from measurement_window import MeasurementWindow
    from workload_metadata import snapshot
    import pymysql
    att = json.loads((ROOT/"results/main-live-verified.json").read_text())
    if stage != "sweep_memoryforge_shared_billing_" + att["sha"][:8]:
        raise ValueError(stage)
    folder = ROOT/"results"/stage
    folder.mkdir()
    window = MeasurementWindow(folder)
    create(stage)
    snapshot("memoryforge",folder,"shared monthly billing scope")
    env = dict(os.environ, AGENT_MEMORY_MATRIXONE_USAGE_URL="mysql+pymysql://root:111@127.0.0.1:16001/"+stage)
    for phase in ("write", "cold", "reference"):
        if phase == "reference":
            env.pop("AGENT_MEMORY_MATRIXONE_USAGE_URL")
        with (folder/(phase+".log")).open("xb") as log:
            subprocess.run([ROOT/"memoryforge-venv/bin/python", Path(__file__), phase, folder], cwd=ROOT,
                           env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
    native=json.loads((folder/"cold.json").read_text())
    assert native==json.loads((folder/"reference.json").read_text())
    acknowledged=[r for r in json.loads((folder/"events.json").read_text()) if "id" in r]
    expected=sorted((row["id"],"bill-"+str(row["key"]),row["input"],row["output"]) for row in acknowledged)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=stage) as db, db.cursor() as cursor:
        cursor.execute("SELECT id,trace_id,input_tokens,output_tokens FROM usage_events ORDER BY id")
        actual=sorted(cursor.fetchall())
    assert expected==actual
    levels=json.loads((folder/"burst-levels.json").read_text())
    digest=hashlib.sha256(json.dumps(actual,separators=(",",":")).encode()).hexdigest()
    dump(folder/"verified.json", dict(build=att["sha"],binary_sha256=att["binary_sha256"],max_clients_attempted=levels[-1]["clients"],
         max_clients_without_errors=max(row["clients"] for row in levels if not row["errors"]),boundary="application error" if levels[-1]["errors"] else "256 simultaneous same-scope requests",
         native_and_sqlite=native,events_sha256=digest,individually_reconciled=len(expected)))
    window.done()


if __name__ == "__main__":
    if len(sys.argv)==2:
        measure(sys.argv[1])
    else:
        application(sys.argv[1],Path(sys.argv[2]))
