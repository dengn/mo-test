"""Reopen the two original application databases after local spill space becomes available."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from component_trial import dump
ROOT=Path(__file__).resolve().parents[1]


def child(project,folder,db):
    if project=="futureagi":
        import futureagi_case
        os.environ["APP_MATRIXONE_URL"]="matrixone://root:111@127.0.0.1:16001/"+db
        futureagi_case.configure()
        from model_hub.metric_prompt_checks import cached_metric_prompt
        from django.db import connections
        from payload_fixture import material
        result=cached_metric_prompt("0")
        expected=material(16777216)
        assert result==expected
        dump(folder/"futureagi-cold.json",dict(bytes=len(result.encode()),sha256=hashlib.sha256(result.encode()).hexdigest()))
        connections.close_all()
    elif project=="graph":
        from graph_payload_outcome import graph_app,brief
        from matrixone_graph import MatrixOneSaver
        with MatrixOneSaver.from_conn_string("mysql://root:111@127.0.0.1:16001/"+db) as saver:
            latest=graph_app(saver).get_state({"configurable":{"thread_id":"thread-0"}})
            dump(folder/"graph-cold.json",dict(checkpoint=latest.config["configurable"]["checkpoint_id"],next=list(latest.next),
                                               values=brief(latest.values.get("value",[]))))
    else:raise ValueError(project)


def main(stage):
    from load_environment import sample
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text());tag=att["sha"][:8]
    assert stage.startswith("sweep_spill_payload_readback_"+tag+"_")
    folder=out/stage;folder.mkdir()
    previous=out/("sweep_graph_payload_outcome_"+tag+"_2")/"matrixone-read.json"
    with (out/".measurement-window.lock").open("a") as window:
        fcntl.flock(window,fcntl.LOCK_EX)
        environment=sample(folder)
        dump(folder/"environment.json",environment)
        assert environment["default_spill_ceiling_estimate_bytes"]>=64*(1<<20),environment["disk_free_bytes"]
        for key in ("graph","futureagi"):
            db="sweep_size_"+key+"_"+tag+"_16777216"
            env=dict(os.environ,PYTHONPATH=str(ROOT.parent/"matrixone-sqlalchemy"),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
            with (folder/(key+".log")).open("xb") as log:
                subprocess.run([ROOT/(key+"-venv")/"bin/python",Path(__file__),key,folder,db],cwd=ROOT,
                    env=env,stdout=log,stderr=subprocess.STDOUT,timeout=180,check=True)
    verify_readback(folder)


def verify_readback(folder):
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text());tag=att["sha"][:8]
    environment=json.loads((folder/"environment.json").read_text())
    previous=out/("sweep_graph_payload_outcome_"+tag+"_2")/"matrixone-read.json"
    graph=json.loads((folder/"graph-cold.json").read_text())
    snapshot=json.loads(previous.read_text())["by_checkpoint"][-1]
    reference=json.loads(previous.with_name("sqlite-read.json").read_text())
    assert graph["checkpoint"]==snapshot["checkpoint"] and graph["values"][:1]==snapshot["values"]
    assert snapshot["next"]==["respond"] and graph["next"]==reference["next"]==[] and graph["values"]==reference["values"]
    code=(ROOT/"sources/langgraph/libs/langgraph/langgraph/pregel/main.py").read_text()
    assert "live=CONFIG_KEY_CHECKPOINT_ID not in config[CONF]" in code and "if live and saved.pending_writes:" in code
    future=json.loads((folder/"futureagi-cold.json").read_text())
    original=json.loads((out/("sweep_size_futureagi_"+tag+"_16777216")/"payload.json").read_text())
    assert original["write_ack"] and future["sha256"]==original["sha256"]
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],bytes=16777216,
        free_bytes=environment["disk_free_bytes"],spill_ceiling_estimate=environment["default_spill_ceiling_estimate_bytes"],
        graph_default_get_state_recovered=True,graph_live_matches_sqlite_terminal=True,graph_next=graph["next"],
        graph_historical_next=snapshot["next"],graph_live_state_uses_saved_pending_writes=True,graph_invoke_acknowledged=False,futureagi_acknowledged_value_recovered=True,
        futureagi_sha256=future["sha256"],source_databases_changed=False))


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="verify-existing":verify_readback(ROOT/"results"/sys.argv[2])
    elif len(sys.argv)==2:main(sys.argv[1])
    else:child(sys.argv[1],Path(sys.argv[2]),sys.argv[3])
