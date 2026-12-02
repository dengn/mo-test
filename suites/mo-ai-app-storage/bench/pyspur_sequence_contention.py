"""Exercise output-file creation and attribute database sequence errors on the pinned service."""
import asyncio
import fcntl
import json
from pathlib import Path
import sys
import time

import pymysql
from app_sweep import create
from measurement_window import active_case
from payload_fixture import for_record
from service_steady import build
from workload_metadata import snapshot

root=Path(__file__).resolve().parents[1]
out=root/"results"
live=json.loads((out/"main-live-verified.json").read_text())
stage="sweep_pyspur_sequence_"+live["sha"][:8]+"_1"
folder=out/stage

async def measure():
    op,cold=await build("pyspur",stage,folder)
    keys,failed,levels=[],[],[]
    first=0
    with (folder/"calls.jsonl").open("x") as journal:
        for concurr,requests in ((1,24),(8,192),(16,384),(32,384),(1,24)):
            queue=iter(range(first,first+requests))
            failures=[]
            start=time.monotonic()
            async def worker():
                for key in queue:
                    try:
                        await op("write",key)
                    except Exception as exc:
                        original=getattr(exc,"orig",exc)
                        error=dict(key=key,code=original.args[0] if original.args else None,message=str(original))
                        failures.append(error)
                        failed.append(key)
                        item=["error",key,error]
                    else:
                        keys.append(key)
                        item=["ack",key]
                    journal.write(json.dumps(item)+"\n")
            await asyncio.gather(*(worker() for _ in range(concurr)))
            journal.flush()
            levels.append(dict(writers=concurr,calls=requests,ack=requests-len(failures),errors=failures,elapsed_s=time.monotonic()-start))
            (folder/"levels.json").write_text(json.dumps(levels,indent=2))
            first+=requests
    await cold(keys)
    def filename(key):
        return for_record(f"样本 {key} 🪶",key)+".jsonl"
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=stage,autocommit=True) as db,db.cursor() as c:
        c.execute("SELECT file_name FROM output_files")
        stored=[r[0] for r in c.fetchall()]
    assert len(stored)==len(set(stored)) and all(filename(k) in stored for k in keys+[-1])
    failure_visibility={str(k):(filename(k) in stored) for k in failed}
    assert not any(failure_visibility.values()) and len(stored)==len(keys)+1
    sequence_errors=[e for level in levels for e in level["errors"] if e["code"]==20101 and "acquire the sequence row within 8 attempts" in e["message"]]
    result=dict(build=live["sha"],binary_sha256=live["binary_sha256"],application="PySpur OutputFileModel and get_output_file",
                requested=first,verified_acknowledged=len(keys),sequence_allocation_errors=len(sequence_errors),
                other_errors=len(failed)-len(sequence_errors),failed_calls_found_in_database=failure_visibility,
                source_location="pkg/sql/plan/function/seqfunc_autonomous.go",baseline_and_recovery_serial_acks=[levels[0]["ack"],levels[-1]["ack"]])
    (folder/"verified.json").write_text(json.dumps(result,indent=2))
    print({k:v for k,v in result.items() if k!="failed_calls_found_in_database"},flush=True)

if __name__=="__main__":
    folder.mkdir()
    with (out/".measurement-window.lock").open("a") as gate:
        while True:
            fcntl.flock(gate,fcntl.LOCK_EX)
            if (root.parent/"current-batch").resolve()!=root:sys.exit(75)
            if not active_case(out):break
            fcntl.flock(gate,fcntl.LOCK_UN)
            time.sleep(.4)
        create(stage)
        snapshot("pyspur",folder,"output file ID allocation under concurrent application writes")
        asyncio.run(measure())
