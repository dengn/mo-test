"""Measure an application's write and cold retrieval for one exact-size synthetic text value."""
import asyncio
import hashlib
import json
import subprocess
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from app_sweep import create, build_adapter
from component_trial import dump
from payload_fixture import material, FIELDS
from workload_metadata import snapshot

def gruai_reference(root,folder,size,attempt,expected_digest):
    kit=root/"npm-gruai"
    script=kit/(root.name+"-field-case.ts")
    shutil.copyfile(root/"bench/gruai-field-case.ts",script)
    result=folder/"sqlite-retained-value.json"
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        env=dict(os.environ,GRUAI_EVENT_SQLITE_PATH=str(Path(scratch)/"reference.sqlite"))
        env.pop("GRUAI_MATRIXONE_URL",None)
        for phase in ("write","read"):
            subprocess.run([root/"npm-vane/node_modules/.bin/tsx",script,phase,result,"record-0"],cwd=kit,
                env=env,input=material(size).encode() if phase=="write" else b"",check=True,timeout=90)
    observed=json.loads(result.read_text())
    if observed!={"bytes":size,"sha256":expected_digest}:raise ValueError("SQLite payload differs")
    attempt["reference_accepted_full_payload"]="SQLite"

async def main(project, db, size):
    root=Path(__file__).resolve().parents[1]
    folder=root/"results"/db
    folder.mkdir()
    os.environ["MO_APP_PAYLOAD_BYTES"]=str(size)
    payload=material(size).encode()
    assert len(payload)==size
    receipt=dict(project=project,sized_field=FIELDS[project],bytes=size,sha256=hashlib.sha256(payload).hexdigest(),write_ack=False,cold_verified=False)
    del payload
    material.cache_clear()
    import pymysql
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111") as db_conn,db_conn.cursor() as cursor:
        cursor.execute("SELECT @@max_allowed_packet")
        receipt["server_max_allowed_packet"]=int(cursor.fetchone()[0])
    snapshot(project,folder,"payload")
    create(db)
    operation,cold=await build_adapter(project,db,folder)
    from failed_payload_state import inspect
    dump(folder/"before-write.json",inspect(db,project))
    from load_environment import sample
    measured={"before_write":sample(folder)}
    started_cold=False
    try:
        started=time.monotonic()
        await operation("write",0)
        measured["after_write"]=sample(folder)
        receipt.update(write_ack=True,write_seconds=time.monotonic()-started)
        dump(folder/"payload.json",receipt)
        started=time.monotonic()
        started_cold=True
        await cold([0])
        measured["after_cold"]=sample(folder)
        receipt.update(cold_verified=True,cold_seconds=time.monotonic()-started)
        if project=="deplao":
            env=dict(os.environ,NODE_PATH=str(root/"npm-ogam/node_modules"))
            env.pop("DEPLAO_PLUGIN_LOG_MATRIXONE_URL",None)
            baseline=folder/"sqlite-retained-value.json"
            command=[root/"npm-vane/node_modules/.bin/tsx",root/"bench/deplao-case.ts"]
            for phase in ("payload-write","payload-read"):
                subprocess.run([*command,phase,folder/"reference.sqlite",baseline],env=env,check=True,timeout=60,
                    input=material(size).encode() if phase=="payload-write" else b"")
            native=json.loads((folder/"retained-value.json").read_text())
            assert native==json.loads(baseline.read_text())
            receipt.update(retained_utf8_bytes=native["utf8_bytes"],retained_utf16_units=native["utf16_units"],
                           retained_sha256=native["sha256"],application_truncated=native["utf8_bytes"]<size,
                           matched_sqlite=True)
    except Exception as exc:
        measured["at_error"]=sample(folder)
        receipt["cold_verified"]=False
        receipt["error"]=str(exc)[:1200]
        chain=[]
        cause=exc
        seen=set()
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause))
            chain.append({"type":type(cause).__name__,"message":str(cause)[:1200]})
            cause=cause.__cause__ or (None if cause.__suppress_context__ else cause.__context__)
        receipt["exception_chain"]=chain
        from payload_server_error import packet_error
        if not receipt["write_ack"]:
            try:
                native_error=packet_error(folder,receipt,measured)
                if native_error:receipt["native_server_error"]=native_error
            except (OSError,ValueError,KeyError) as log_error:
                receipt["native_log_lookup_error"]=str(log_error)[:300]
        if not started_cold:
            try:await cold([])
            except Exception as cleanup_error:receipt["cleanup_error"]=str(cleanup_error)[:600]
        if not receipt["write_ack"]:
            try:dump(folder/"after-rejection.json",inspect(db,project,True))
            except Exception as audit_error:receipt["state_audit_error"]=str(audit_error)[:600]
            if project=="gruai":
                try:gruai_reference(root,folder,size,receipt,receipt["sha256"])
                except Exception as ref_error:receipt["reference_error"]=str(ref_error)[:800]
        raise
    finally:
        dump(folder/"payload-resources.json",measured)
        dump(folder/"payload.json",receipt)

if __name__=="__main__":asyncio.run(main(sys.argv[1],sys.argv[2],int(sys.argv[3])))
