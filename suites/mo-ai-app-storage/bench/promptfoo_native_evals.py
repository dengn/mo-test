"""Verify the application's ordinary trace API with native evaluation parents and no local SQLite file."""
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pymysql
from component_promptfoo import exercise
from component_trial import dump
from workload_metadata import snapshot

def main(stage):
    root=Path(__file__).resolve().parents[1];out=root/"results"
    assert re.fullmatch(r"sweep_promptfoo_native_evals_[0-9a-f]{8}_[0-9]+",stage)
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        att=json.loads(subprocess.check_output([root/'venv/bin/python',root/'bench/main_ready.py'],text=True))
        case=out/stage;case.mkdir()
        snapshot("promptfoo",case,"native-evaluation-parent")
        dump(case/'service-identity.json',att)
        with pymysql.connect(host='127.0.0.1',port=16001,user='root',password='111',autocommit=True) as conn,conn.cursor() as cur:
            cur.execute('CREATE DATABASE `'+stage+'`')
        source=root/'sources/promptfoo-eval-ownership'
        os.environ['PROMPTFOO_CASE_SOURCE']=str(source)
        baseline=asyncio.run(exercise('sqlite://',case,'sqlite'))
        native=asyncio.run(exercise('mysql+asyncmy://root:111@127.0.0.1:16001/'+stage,case,'matrixone'))
        assert native==baseline and not (case/'matrixone-config/promptfoo.db').exists()
        with pymysql.connect(host='127.0.0.1',port=16001,user='root',password='111',database=stage) as db,db.cursor() as cur:
            cur.execute('SHOW TABLES')
            tables=sorted(row[0] for row in cur)
            assert tables==['evals','promptfoo_trace_schema','spans','traces'],tables
            for table in tables:
                cur.execute('SHOW CREATE TABLE '+table)
                dump(case/(table+'-definition.json'),cur.fetchone())
            cur.execute('SELECT COUNT(*) FROM spans')
            assert cur.fetchone()==(2,)
        patch=subprocess.check_output(['git','-C',source,'diff','HEAD'])
        dump(case/'verified.json',dict(build=att['sha'],binary_sha256=att['binary_sha256'],candidate_sha256=hashlib.sha256(patch).hexdigest(),
            tables=tables,native_sqlite_file_created=False,absent_eval_rejected=True,expired_trace_and_span_purged=True,
            retained_reference_state=baseline))
if __name__=='__main__':main(sys.argv[1])
