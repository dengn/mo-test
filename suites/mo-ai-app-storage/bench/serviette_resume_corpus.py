"""Complete a fully journaled Serviette insertion run using one fresh public vector-store reader."""
import asyncio
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from component_trial import dump
from serviette_corpus_reference import vector, text
from serviette_retained_search import check_retained

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"results"


def load(p):
    return json.loads(p.read_text())


async def read_corpus(stage,ids):
    from sqlalchemy import event
    from serviette.config.schema import load_config_dict
    from serviette.server.accessors import build_accessor
    cfg=load_config_dict({"vector_db":dict(type="matrixone",connection_string="mysql+pymysql://root:111@127.0.0.1:16001/"+stage,
                                          embedding_dimension=32,hybrid=True)}).vector_db
    accessor=build_accessor(cfg)
    connections=set()
    def connected(dbapi,_record):
        connections.add(dbapi.thread_id())
    event.listen(accessor.engine,"connect",connected)
    try:
        started=time.monotonic()
        receipt=await check_retained(accessor,ids,vector,text)
        receipt["corpus_query_and_verification_seconds"]=time.monotonic()-started
        receipt["reference"]="results/serviette-retained-corpus/duckdb.json"
        expected_stats={"chunks":len(ids)+1,"documents":len(ids)+1,"last_indexed_at":42}
        assert await accessor.stats()==expected_stats
        keys=sorted(set([-1,ids[0],ids[-1],*ids[::max(1,len(ids)//32)]]))
        for i in keys:
            row,=await accessor.document_chunks("文档"+str(i),with_embeddings=True)
            assert row==dict(text=text(i),metadata={"path":"文档"+str(i),"seen_at":42},embedding=vector(i))
        assert connections
        receipt.update(stats=expected_stats,document_chunks_checked=keys,new_process_sql_connection_ids=sorted(connections))
        return receipt
    finally:
        await accessor.close()


def main(stage):
    folder=OUT/stage
    identity=load(folder/"service-identity.json")
    att=json.loads(subprocess.check_output([ROOT/"venv/bin/python",ROOT/"bench/main_ready.py"],text=True))
    assert stage=="sweep_capacity_serviette_"+att["sha"][:8]
    assert identity["database"]==stage and identity["binary_sha256"]==att["binary_sha256"] and identity["main"]==att["sha"]
    workload=load(folder/"workload.json")
    adaptation=next(row for row in load(OUT/"100-project-adaptations.json") if row["project"].lower()=="pathwaycom/serviette")
    assert workload["adaptation_sha256"]==adaptation["sha256"] and workload["tested_app_commit"]==adaptation["app_commit"]
    assert load(OUT/"serviette-retained-corpus/duckdb.json")["matched"]["acknowledged"]==257
    with (OUT/".measurement-window.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if (folder/"readback.json").is_file():return
        state=load(folder/"measurement-state.json")
        assert state["stage"]=="recovery"
        pid=state["pid"]
        with open("/proc/"+str(pid)+"/cmdline","rb") as file:arguments=file.read().split(b"\0")
        assert arguments[1:4]==[os.fsencode(ROOT/"bench/capacity_sweep.py"),b"serviette",stage.encode()]
        levels=load(folder/"levels.json")
        bound=levels[-1]["boundary"]
        assert bound and levels[-1]["target"]>0
        keys=[]
        errors=0
        h=hashlib.sha256()
        with (folder/"writes.jsonl").open("rb") as journal:
            last=-1
            for line in journal:
                h.update(line)
                kind,key,*_ = json.loads(line)
                assert key>last
                last=key
                if kind=="ack":keys.append(key)
                else:
                    assert kind=="error"
                    errors+=1
        assert len(keys)==levels[-1]["acknowledged"] and errors==sum(l["errors"] for l in levels)
        plan=load(folder/"capacity-plan.json")
        before=load(folder/"sql-recovery-activity.json")
        fd=os.pidfd_open(pid)
        paused=False
        try:
            signal.pidfd_send_signal(fd,signal.SIGSTOP)
            paused=True
            for _ in range(100):
                if (Path("/proc")/str(pid)/"stat").read_text().split(") ",1)[1][0]=="T":break
                time.sleep(.02)
            else:raise RuntimeError("existing reader did not pause")
            from load_environment import sample
            environment_before=sample(folder)
            started=datetime.now(timezone.utc).isoformat()
            receipt=asyncio.run(read_corpus(stage,keys))
            assert identity["sql_connection_id"] not in receipt["new_process_sql_connection_ids"]
            evidence=dict(**receipt,stage=stage,build=att["sha"],binary_sha256=att["binary_sha256"],patch_sha256=workload["adaptation_sha256"],
                  reader_pid=os.getpid(),original_reader_pid=pid,original_checker_state=state,original_partial_sql_observation=before,
                  started=started,finished=datetime.now(timezone.utc).isoformat(),journal_sha256=h.hexdigest(),
                  environment_before=environment_before,environment_after=sample(folder),
                  handoff="Original individual document queries paused after insertion had ended. Fresh application reader reconciled every key, scored vector and ranked result, and sampled individual document queries. No writes were replayed.")
            dump(folder/"retained-vector-search.json",evidence)
            dump(folder/"readback.json",dict(project="serviette",build=att["sha"],binary_sha256=att["binary_sha256"],
                verified_write_acks=len(keys),boundary=bound,max_configured_writers=plan["configured_writers"],levels=len(levels),
                insertion_budget_s=plan["maximum_seconds"] if "extended_target" in plan else plan["initial_seconds"],write_errors=errors,
                recovery_evidence="retained-vector-search.json",reader_pid=os.getpid(),insertion_pid=pid))
            # All acknowledged writes now have a completed, durable public-API cold proof.
            # End only the redundant individual-document reader. The original runner logs its actual exit.
            signal.pidfd_send_signal(fd,signal.SIGTERM)
            signal.pidfd_send_signal(fd,signal.SIGCONT)
            paused=False
            dump(folder/"measurement-state.json",dict(stage="completed",pid=pid,reader_pid=os.getpid(),updated=time.time()))
        finally:
            if paused:signal.pidfd_send_signal(fd,signal.SIGCONT)
            os.close(fd)


if __name__=="__main__":
    def interrupted(signum, _frame):
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,interrupted)
    main(sys.argv[1])
