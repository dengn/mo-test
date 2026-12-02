"""Run RAGFlow's original SQLite and MatrixOne DAO tests from the pinned native application binary."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import pymysql
from component_trial import dump

root = Path(__file__).resolve().parents[1]
version = json.loads(subprocess.check_output([root/"venv/bin/python",root/"bench/main_ready.py"],text=True))
name = "native_ragflow_" + version["sha"][:8] + os.environ.get("RAGFLOW_CASE_TRY","")
out = root/"results"/name
out.mkdir()
source = root/"sources/ragflow"
manifest = json.loads((root/"results/package-versions/native-binaries.json").read_text())["ragflow"]
binary = root/manifest["path"]
assert subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip()==manifest["app_commit"]
with binary.open("rb") as f:
    assert hashlib.file_digest(f,"sha256").hexdigest()==manifest["sha256"]
tests=re.findall(r"^func (TestChatSessionDAO\w+)\(",(source/"internal/dao/chat_session_test.go").read_text(),re.M)
assert tests
with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db,db.cursor() as cur:
    for test in tests:
        cur.execute(f"CREATE DATABASE `{name}_{hashlib.sha256(test.encode()).hexdigest()[:12]}`")
results={}
for kind in ("reference","matrixone"):
    env=dict(os.environ)
    env.pop("RAGFLOW_MATRIXONE_TEST_PREFIX",None)
    if kind=="matrixone":
        env["RAGFLOW_MATRIXONE_TEST_PREFIX"]=name
    env["LD_LIBRARY_PATH"]=os.pathsep.join([str(root.parent/"cache/ragflow-native/lib"),str(root.parent/"cache/debian-linker/unpack/usr/lib/x86_64-linux-gnu")])
    log=out/(kind+".log")
    with log.open("x") as stream:
        run=subprocess.run([binary,"-test.v","-test.run=^TestChatSessionDAO","-test.timeout=10m"],
                           env=env,cwd=source/"internal/dao",stdout=stream,stderr=subprocess.STDOUT,timeout=610)
    passed=set(re.findall(r"^--- PASS: (TestChatSessionDAO\w+) \(",log.read_text(),re.M))
    missing=sorted(set(tests)-passed)
    results[kind]=dict(expected=tests,missing=missing,exit=run.returncode)
    dump(out/"tests.json",results)
    if run.returncode or missing:raise RuntimeError((kind,run.returncode,missing))
dump(out/"verified.json",dict(project="ragflow",build=version["sha"],
    scope="Upstream Go chat-session DAO tests for filters, search, order, pagination and updates on SQLite and MatrixOne.",
    cases=tests,binary=manifest))
