"""Locate and repeat the low-disk MLflow GET history page-size boundary for a single retained run."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from mlflow_metric_pages import root, out, live, tag, name, control, route

previous = out / ("sweep_mlflow_metric_pages_" + tag + "_1")
folder = out / ("sweep_mlflow_metric_page_limit_" + tag + "_1")

def probe(backend):
    from mlflow.server import app

    context = json.loads((previous / (backend + ".json")).read_text())
    client = app.test_client()
    tested = []
    def fetch(size):
        response = client.get(route, query_string={"run_id": context["run_id"], "metric_key": "loss",
                                                   "max_results": size})
        payload = response.get_json()
        success = response.status_code == 200
        if success:
            actual = [[int(m["step"]), m["value"], int(m["timestamp"])] for m in payload["metrics"]]
            assert actual == context["entries"] and not payload.get("next_page_token")
        else:
            assert "top spill disk budget exceeded" in payload["message"], payload
        tested.append(dict(requested=size, http=response.status_code, result=payload))
        return success

    low, high = 5, 25000
    if backend == "matrixone":
        assert fetch(low)
        if fetch(high):
            raise RuntimeError("Default request now succeeds. The low-disk boundary has moved.")
        while high - low > 1:
            midpoint = (low + high) // 2
            if fetch(midpoint):
                low = midpoint
            else:
                high = midpoint
        for _ in range(2):
            assert fetch(low) and not fetch(high)
    else:
        mo = json.loads((folder / "matrixone.json").read_text())
        low, high = mo["last_accepted"], mo["first_rejected"]
        for size in (low, high, 25000):
            assert fetch(size)
    (folder / (backend + ".json")).write_text(json.dumps(dict(last_accepted=low,first_rejected=high,
                                                              cases=tested), indent=2))

def main():
    folder.mkdir(exist_ok=True)
    with (out / ".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        assert (root.parent / "current-batch").resolve() == root
        free = shutil.disk_usage(root).free
        for backend, uri in (("matrixone", f"mysql+pymysql://root:111@127.0.0.1:16001/{name}"),
                             ("sqlite", f"sqlite:///{control}")):
            env = dict(os.environ, _MLFLOW_SERVER_FILE_STORE=uri, MLFLOW_ENABLE_TELEMETRY="false",
                       _MLFLOW_SERVER_ARTIFACT_ROOT=folder.as_uri(), OPENBLAS_NUM_THREADS="1")
            with (folder / (backend + ".log")).open("w") as log:
                subprocess.run([sys.executable, __file__, backend], env=env, stdout=log, stderr=log,
                               check=True, timeout=120)
    mo = json.loads((folder / "matrixone.json").read_text())
    verdict = dict(build=live["sha"], disk_free_at_probe=free, run_id=json.loads((previous / "matrixone.json").read_text())["run_id"],
                   stored_metrics=5, route=route, largest_successful_requested_page=mo["last_accepted"],
                   next_request_rejected=mo["first_rejected"], adjacent_pair_confirmations=3,
                   sqlite_all_five_samples_match=True, matrixone_cases=len(mo["cases"]))
    (folder / "verified.json").write_text(json.dumps(verdict, indent=2))
    print(json.dumps(verdict), flush=True)

if __name__ == "__main__":
    if len(sys.argv) > 1:
        probe(sys.argv[1])
    else:
        main()
