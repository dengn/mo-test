"""Compare the configured application trace store with its original evaluation ownership and text behavior."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pymysql
from component_trial import dump
from workload_metadata import snapshot

def main(stage, candidate=None):
    root=Path(__file__).resolve().parents[1]
    out=root/"results"
    assert re.fullmatch(r"sweep_promptfoo_eval_baseline_[0-9a-f]{8}_[0-9]+",stage)
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        att=json.loads(subprocess.check_output([root/"venv/bin/python",root/"bench/main_ready.py"],text=True))
        folder=out/stage
        folder.mkdir()
        snapshot("promptfoo",folder,"evaluation-ownership-and-span-fields")
        dump(folder/"service-identity.json",att)
        with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as cur:
            cur.execute("CREATE DATABASE `"+stage+"`")
        source=(root/"sources"/candidate).resolve() if candidate else (root/"sources/promptfoo").resolve()
        results={}
        for backend in ("sqlite","matrixone"):
            case=folder/backend
            case.mkdir()
            env=dict(os.environ,PROMPTFOO_CASE_SOURCE=str(source),PROMPTFOO_CONFIG_DIR=str(case),PROMPTFOO_DISABLE_TELEMETRY="1",PROMPTFOO_DISABLE_FILE_LOGGING="true")
            env.pop("PROMPTFOO_TRACE_MATRIXONE_URL",None)
            if backend=="matrixone":env["PROMPTFOO_TRACE_MATRIXONE_URL"]="mysql://root:111@127.0.0.1:16001/"+stage
            records={}
            for phase in ("write","before","delete","after"):
                target=folder/(backend+"-"+phase+".json")
                subprocess.run([root/"npm-vane/node_modules/.bin/tsx",root/"bench/promptfoo-evaluation-case.ts",phase,target],
                               cwd=root,env=env,check=True,timeout=180)
                records[phase]=json.loads(target.read_text())
            ack={r["id"]:r for r in records["write"]["fields"] if r["accepted"]}
            for cold in ("before","after"):
                row=records[cold]
                assert row["keep"] and row["rawSampleBytes"]==1024 and row["defaultSampleCodeUnits"]==401
                assert row["rawSampleSha256"]==hashlib.sha256(b"x"*1024).hexdigest()
                assert set(ack)=={s["id"] for s in row["signatures"]}
                for s in row["signatures"]:
                    item=ack[s["id"]]
                    prefix="name" if item["field"]=="name" else "status"
                    assert (s[prefix+"Bytes"],s[prefix+"Sha256"])==(item["size"],hashlib.sha256(b"x"*item["size"]).hexdigest())
            assert records["before"]["deleted"]
            results[backend]=records
        sql=results["sqlite"]
        assert not sql["before"]["orphan"] and not sql["after"]["deleted"] and not sql["after"]["deletedEvaluationResults"]
        assert all(r["accepted"] for r in sql["write"]["fields"])
        if candidate:
            native=results["matrixone"]
            assert native["before"]==sql["before"] and native["after"]==sql["after"]
            assert native["write"]["fields"]==sql["write"]["fields"] and native["write"]["orphan"]!="accepted"
        patch=subprocess.check_output(["git","-C",source,"diff","HEAD"])
        dump(folder/"comparison.json",dict(tested_patch_sha256=hashlib.sha256(patch).hexdigest(),candidate=bool(candidate),build=att["sha"],binary_sha256=att["binary_sha256"],
             reference="Promptfoo TraceStore, SQLite/libSQL with upstream Drizzle trace migrations and actual transactional evaluation deletion helper",
             sql_schema_fixture="evals primary key only; two pre-existing evaluations",outcomes=results))

if __name__=="__main__":main(*sys.argv[1:])
