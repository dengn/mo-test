"""Inspect the persisted graph after a refused checkpoint and compare the same invocation with SQLite."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

from component_trial import dump
from payload_fixture import material

ROOT=Path(__file__).resolve().parents[1]


def graph_app(saver):
    from component_graph import State
    from langgraph.graph import END,START,StateGraph

    flow=StateGraph(State)
    flow.add_node("respond",lambda state:{"value":["答复 "+state["value"][-1]]})
    flow.add_edge(START,"respond")
    flow.add_edge("respond",END)
    return flow.compile(checkpointer=saver)


def brief(values):
    return [dict(bytes=len(v.encode()),sha256=hashlib.sha256(v.encode()).hexdigest()) for v in values]


def worker(phase,folder,case,size):
    from langgraph.checkpoint.sqlite import SqliteSaver
    from matrixone_graph import MatrixOneSaver

    if phase.startswith("sqlite"):
        holder=SqliteSaver.from_conn_string(str(folder/"reference.sqlite"))
    else:
        holder=MatrixOneSaver.from_conn_string("mysql://root:111@127.0.0.1:16001/"+case)
    scope={"configurable":{"thread_id":"thread-0"}}
    with holder as saver:
        flow=graph_app(saver)
        if phase=="sqlite-write":
            saver.setup()
            got=flow.invoke({"value":[material(size)]},scope)
            assert brief(got["value"])==brief([material(size),"答复 "+material(size)])
            return
        if phase=="matrixone-read":
            seed=flow.get_state({"configurable":{"thread_id":"thread--1"}})
            assert seed.values["value"]==["问 -1","答复 问 -1"]
        def view(state):
            return dict(values=brief(state.values.get("value",[])),next=list(state.next),
                        checkpoint=state.config["configurable"].get("checkpoint_id"))
        if phase=="sqlite-read":
            receipt=view(flow.get_state(scope))
            receipt["history"]=[view(s) for s in flow.get_state_history(scope)]
        else:
            import pymysql
            from pymysql.err import OperationalError
            try:
                latest=view(flow.get_state(scope))
                receipt={"normal_lookup":latest}
            except OperationalError as exc:
                if exc.args[0]!=3015 or "spill disk budget exceeded" not in str(exc):raise
                receipt={"normal_lookup_error":str(exc)}
            with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=case) as db,db.cursor() as c:
                c.execute("SELECT checkpoint_id FROM checkpoints WHERE thread_id=%s",("thread-0",))
                ids=sorted(row[0] for row in c.fetchall())
            receipt["by_checkpoint"]=[]
            for key in ids:
                try:
                    state=flow.get_state({"configurable":{"thread_id":"thread-0","checkpoint_ns":"","checkpoint_id":key}})
                    entry=view(state)
                except OperationalError as exc:
                    if exc.args[0]!=3015 or "spill disk budget exceeded" not in str(exc):raise
                    entry=dict(checkpoint=key,read_error=str(exc))
                receipt["by_checkpoint"].append(entry)
        dump(folder/(phase+".json"),receipt)


def audit(stage):
    import fcntl
    import pymysql
    from payload_queue import boundary_for
    out=ROOT/"results"
    att=json.loads((out/"main-live-verified.json").read_text())
    tag=att["sha"][:8]
    assert stage.startswith("sweep_graph_payload_outcome_"+tag+"_")
    case=f"sweep_size_graph_{tag}_16777216"
    payload=out/case/"payload.json"
    source=json.loads(payload.read_text())
    assert not source["write_ack"] and source["bytes"]==16777216
    log=out/("size-"+case+".log")
    lines=log.read_text().splitlines()
    codes={}
    for code,pattern in ((13125,"packet bigger than"),(2013,"Lost connection")):
        codes[code]=next(l.strip() for l in lines if "OperationalError:" in l and f"({code}," in l and pattern in l)
    folder=out/stage;folder.mkdir()
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        phases=["sqlite-write","sqlite-read","matrixone-read"]
        prior=out/(stage.rsplit("_",1)[0]+"_1")/"sqlite-read.json"
        if prior.is_file() and prior.parent!=folder:
            stock=json.loads(prior.read_text())
            assert stock["values"]==brief([material(source["bytes"]),"答复 "+material(source["bytes"])])
            assert stock["next"]==[]
            dump(folder/"sqlite-read.json",stock)
            dump(folder/"reference-reused.json",dict(cold_evidence=str(prior.relative_to(out)),
                  source_file_sha256=hashlib.sha256(prior.read_bytes()).hexdigest()))
            phases=["matrixone-read"]
        for phase in phases:
            with (folder/(phase+".log")).open("xb") as stream:
                subprocess.run([ROOT/"graph-venv/bin/python",Path(__file__),phase,folder,case,str(source["bytes"])],
                    cwd=ROOT,check=True,stdout=stream,stderr=subprocess.STDOUT,timeout=240)
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=case) as db,db.cursor() as cur:
            details={}
            for table in ("checkpoint_blobs","checkpoint_writes","checkpoints"):
                cur.execute(f"SELECT thread_id,COUNT(*) FROM {table} GROUP BY thread_id")
                details[table]=dict(cur.fetchall())
            dump(folder/"native-rows.json",details)
    stock=json.loads((folder/"sqlite-read.json").read_text())
    native=json.loads((folder/"matrixone-read.json").read_text())
    expected=brief([material(source["bytes"]),"答复 "+material(source["bytes"])])
    assert stock["values"]==expected and stock["next"]==[]
    last=native.get("normal_lookup") or (native["by_checkpoint"][-1] if native["by_checkpoint"] else None)
    full=last["values"]==expected and last["next"]==[] if last and "values" in last else None
    dump(folder/"verified.json",dict(build=att["sha"],binary_sha256=att["binary_sha256"],
        tested_bytes=source["bytes"],server_max_allowed_packet=source["server_max_allowed_packet"],
        upstream_reference="LangGraph SqliteSaver",sqlite_cold_completed=True,native_write_acknowledged=False,
        native_cold_state_matches_final=full,native_cold_state_basis="live lookup" if native.get("normal_lookup") else "explicitly addressed historical checkpoint",native_next=last.get("next") if last else None,
        native_default_cold_error=native.get("normal_lookup_error"),native_checkpoint_ids_read=sum("values" in row for row in native["by_checkpoint"]),checkpoint_rows_for_failed_thread=details["checkpoints"].get("thread-0",0),
        original_seed_verified=True,exception_order=[codes[13125],codes[2013]],log=log.name,
        payload_sha256=source["sha256"],result_folder=case))
    # Preserve the original write receipt and add the earlier error from its original traceback.
    evidence=dict(exception_chain=[dict(type="OperationalError",message=codes[c]) for c in (2013,13125)],
                  root_error_log=log.name,recovery_evidence=str((folder/"verified.json").relative_to(out)))
    source.update(evidence)
    dump(payload,source)
    aggregate=out/("payload_graph_"+tag)
    levels=json.loads((aggregate/"levels.json").read_text())
    assert levels[-1]["folder"]==case
    levels[-1].update(evidence)
    dump(aggregate/"levels.json",levels)
    boundary=json.loads((aggregate/"boundary.json").read_text())
    boundary.update(boundary=boundary_for(levels[-1]),recovery_evidence=evidence["recovery_evidence"])
    dump(aggregate/"boundary.json",boundary)


if __name__=="__main__":
    if len(sys.argv)==2:audit(sys.argv[1])
    else:worker(sys.argv[1],Path(sys.argv[2]),sys.argv[3],int(sys.argv[4]))
