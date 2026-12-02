"""Read the acknowledged MLflow run through the real tracking REST route on both stores."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
out = root / "results"
live = json.loads((out / "main-live-verified.json").read_text())
tag = live["sha"][:8]
name = "mlflow_main_v37_" + tag
control = out / name / "control.sqlite"
folder = out / ("sweep_mlflow_metric_pages_" + tag + "_1")
route = "/api/2.0/mlflow/metrics/get-history"

def worker(backend):
    from mlflow.server import app

    if backend == "sqlite":
        with sqlite3.connect(f"file:{control}?mode=ro", uri=True) as db:
            [(run_id,)] = db.execute("select run_uuid from runs where name='run-0'").fetchall()
    else:
        original = (out / "MLflow-3.7.log").read_text()
        run_id = re.findall(r"'run_uuid_1': '([a-f0-9]{32})'", original)[-1]
    client = app.test_client()
    params = {"run_id": run_id, "metric_key": "loss", "max_results": 2}
    pages, tokens, entries = [], [], []
    while True:
        response = client.get(route, query_string=params)
        body = response.get_json()
        pages.append({"http_status": response.status_code, "body": body})
        if response.status_code != 200:
            break
        batch = body.get("metrics", [])
        assert len(batch) <= 2
        entries.extend([[int(x["step"]), x["value"], int(x["timestamp"])] for x in batch])
        token = body.get("next_page_token")
        if not token:
            break
        assert token not in tokens and len(tokens) < 5
        tokens.append(token)
        params["page_token"] = token
    (folder / (backend + ".json")).write_text(json.dumps(dict(run_id=run_id, entries=entries, pages=pages)))

def compare():
    folder.mkdir(exist_ok=True)
    disk = shutil.disk_usage(root).free
    with (out / ".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        assert root == (root.parent / "current-batch").resolve()
        for backend, uri in (("sqlite", f"sqlite:///{control}"),
                             ("matrixone", f"mysql+pymysql://root:111@127.0.0.1:16001/{name}")):
            env = dict(os.environ, _MLFLOW_SERVER_FILE_STORE=uri, MLFLOW_ENABLE_TELEMETRY="false",
                       _MLFLOW_SERVER_ARTIFACT_ROOT=folder.as_uri(), OPENBLAS_NUM_THREADS="1")
            with (folder / (backend + ".log")).open("w") as log:
                subprocess.run([sys.executable, __file__, backend], env=env, stdout=log, stderr=log,
                               check=True, timeout=90)
    by_store = {k: json.loads((folder / (k + ".json")).read_text()) for k in ("sqlite", "matrixone")}
    expected = [[i, 1 / (i + 1), 1700000000000 + i] for i in range(5)]
    verified = all(v["entries"] == expected and [len(p["body"]["metrics"]) for p in v["pages"] if p["http_status"] == 200] == [2, 2, 1] and all(p["http_status"] == 200 for p in v["pages"]) for v in by_store.values())
    data = dict(build=live["sha"], route=route, free_bytes=disk, default_source_log="MLflow-3.7.log",
                page_size=2, verified=verified, expected=expected,
                http_statuses={k:[p["http_status"] for p in v["pages"]] for k,v in by_store.items()})
    (folder / ("verified.json" if verified else "observed.json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(data), flush=True)
    return 0 if verified else 1

if __name__ == "__main__":
    if len(sys.argv) == 2:
        worker(sys.argv[1])
    else:
        sys.exit(compare())
