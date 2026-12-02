"""Test the corrected deployment storage on a losslessly cloned legacy snapshot, including abrupt rollback and concurrent growth."""
import asyncio
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pymysql
from app_sweep import create
from component_trial import dump

root=Path(__file__).resolve().parents[1]
out=root/"results"
candidate=json.loads((out/"hayhooks-field-compatibility/candidate.json").read_text())
os.environ["MO_HAYHOOKS_TEST_SOURCE"]=candidate["candidate_source"]
from hayhooks_deployment_payload import SIZE,control,field
from hayhooks.durable.engine import PayloadKind
from hayhooks.durable.matrixone import MatrixOneExecutionStore
from hayhooks.durable.store import StoreConfig

def conn(database):
    return pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=database)
def raw_state(database):
    with conn(database) as db,db.cursor() as cur:
        cur.execute("SELECT OCTET_LENGTH(state),SHA2(state,256),LEFT(state,8) FROM hayhooks_executions WHERE deployment='large-queue'")
        length,digest,start=cur.fetchone()
        cur.execute("SELECT COUNT(*),COALESCE(SUM(OCTET_LENGTH(body)),0),COALESCE(MAX(OCTET_LENGTH(body)),0) FROM hayhooks_execution_parts WHERE deployment='large-queue'")
        count,total,largest=cur.fetchone()
    return dict(header_bytes=int(length),header_sha256=digest,prefix=start,parts=int(count),bytes_in_parts=int(total),largest_part=int(largest))
async def exercise(database,phase,count):
    s=MatrixOneExecutionStore("matrixone://root:111@127.0.0.1:16001/"+database,"large-queue",config=StoreConfig(max_payload_bytes=SIZE))
    module=Path(sys.modules[MatrixOneExecutionStore.__module__].__file__).resolve()
    assert module.is_relative_to(Path(candidate["candidate_source"]))
    await s.initialize()
    if phase=="init":return
    if phase=="crash":
        original=pymysql.cursors.Cursor.execute
        def stop_after_segment(self,query,args=None):
            n=original(self,query,args)
            if isinstance(query,str) and query.startswith("INSERT INTO hayhooks_execution_parts"):
                os._exit(75)
            return n
        pymysql.cursors.Cursor.execute=stop_after_segment
    def body(i):return field("deployment-large-"+str(i),SIZE)
    if phase in ("put","crash"):
        assert (await s.submit(control(count),body(count))).created
        return
    if phase=="cold":
        digests=[]
        for i in range(count):
            row=await s.read(control(i).run_id)
            assert row and row.payloads[PayloadKind.INPUT]==body(i)
            digests.append(hashlib.sha256(row.payloads[PayloadKind.INPUT]).hexdigest())
        assert await s.read(control(count).run_id) is None
        assert (await s.operational_counts(revision="v1"))["nonterminal"]==count
        dump(out/database/("cold-"+str(count)+".json"),digests)
        return
    raise ValueError(phase)

def run(database):
    build=json.loads((out/"main-live-verified.json").read_text())
    tag=build["sha"][:8]
    original="sweep_hayhooks_deployment_payload_"+tag+"_1"
    before=json.loads((out/original/"verified.json").read_text())
    assert before["matrixone_cold_accepted"]==6 and before["redis_cold_accepted"]==8
    folder=out/database
    folder.mkdir()
    create(database)
    def call(phase,arg,code=0):
        proc=subprocess.run([sys.executable,__file__,database,phase,str(arg)],env=os.environ.copy(),timeout=240)
        if proc.returncode!=code:raise RuntimeError(f"{phase}({arg}) returned {proc.returncode}, expected {code}")
    # Run separate native application initializers, then replace only this new test deployment with the old fixture.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for job in [pool.submit(call,"init",i) for i in range(2)]:job.result()
    with conn(database) as db,db.cursor() as cur:
        cur.execute("DELETE FROM hayhooks_executions WHERE deployment='large-queue'")
        cur.execute("INSERT INTO hayhooks_executions SELECT * FROM "+original+".hayhooks_executions WHERE deployment='large-queue'")
        db.commit()
    starting=raw_state(database)
    assert starting["header_bytes"]==before["original_state_column_bytes"] and starting["parts"]==0
    call("crash",6,75)
    after_failure=raw_state(database)
    assert starting==after_failure
    call("cold",6)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for job in [pool.submit(call,"put",i) for i in (6,7)]:job.result()
    call("cold",8)
    latest=raw_state(database)
    assert latest["prefix"]=="parts-v1" and latest["largest_part"]<=1<<20 and latest["bytes_in_parts"]>before["server_max_allowed_packet"]
    expected=json.loads((out/original/"redis-cold.json").read_text())["all_acknowledged_sha256"]
    observed=json.loads((folder/"cold-8.json").read_text())
    assert observed==expected and json.loads((folder/"cold-6.json").read_text())==expected[:6]
    dump(folder/"verified.json",dict(project="hayhooks",build=build["sha"],binary_sha256=build["binary_sha256"],
        app_commit=candidate["commit"],candidate_patch_sha256=candidate["after_patch_sha256"],baseline=original+"/verified.json",
        old_inline_state=starting,after_process_exit_before_commit=after_failure,new_state=latest,compared_reference="Redis",
        acknowledged_inputs=8,bytes_each=SIZE,concurrent_final_writers=2,recovered_input_hashes=observed))
if __name__=="__main__":
    db=sys.argv[1]
    if len(sys.argv)==2:run(db)
    else:asyncio.run(exercise(db,sys.argv[2],int(sys.argv[3])))
